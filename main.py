from typing import Dict
import asyncio
import contextlib
import json
from enum import Enum

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, field_serializer
import uvicorn


app = FastAPI()

WORLD_WIDTH = 80
WORLD_HEIGHT = 60
PLAYER_SPEED = 1
GAME_TICK_RATE = 25


class PlayerState(BaseModel):
    x: int
    y: int
    color: str
    width: int
    height: int


class TileType(int, Enum):
    EMPTY = 0
    WATER = 1
    GRASS = 2
    SAND = 3


class Land(BaseModel):
    # 二次元配列
    grid: list[list[TileType]] = [[TileType.EMPTY for _ in range(WORLD_WIDTH)] for _ in range(WORLD_HEIGHT)]

    @field_serializer('grid', mode='plain')
    @classmethod
    def remove_stopwords(cls, v: str) -> str:
        # TileTypeの値ではなく数値をシリアライズする
        return [[tile.value for tile in row] for row in v]


class World(BaseModel):
    land: Land


class GameState(BaseModel):
    players: Dict[str, PlayerState]  # プレイヤーIDをキーとしたプレイヤー情報の辞書
    world: World = World(land=Land())


# プレイヤー接続と状態を管理するクラス
class ConnectionManager:
    def __init__(self):
        # アクティブなWebSocket接続（プレイヤー）の辞書
        self.active_connections: Dict[str, WebSocket] = {}
        self.websocket_to_client: Dict[WebSocket, str] = {}
        # 簡易的なゲーム状態（例: {user_id: {"x": 10, "y": 20, "color": "blue"}}）
        self.game_state: GameState = GameState(players={})
        self.input_states: Dict[str, Dict[str, bool]] = {}
        self.state_dirty: bool = False

    async def connect(self, client_id: str, websocket: WebSocket):
        await websocket.accept()
        # 既に同じIDが存在する場合は切断扱いにする
        previous_connection = self.active_connections.get(client_id)
        if previous_connection is not None:
            await previous_connection.close()

        self.active_connections[client_id] = websocket
        self.websocket_to_client[websocket] = client_id
        # 接続時にプレイヤー情報を初期化する処理を追加
        width = 50
        height = 50
        self.game_state.players[client_id] = PlayerState(
            x=0,
            y=0,
            color="blue",
            width=width,
            height=height,
        )
        self.input_states[client_id] = {"up": False, "down": False, "left": False, "right": False}
        self.state_dirty = True

    def disconnect(self, websocket: WebSocket):
        client_id = self.websocket_to_client.pop(websocket, None)
        if client_id is None:
            return

        self.active_connections.pop(client_id, None)
        # 接続解除時にゲーム状態からプレイヤー情報を削除する処理を追加
        self.game_state.players.pop(client_id, None)
        self.input_states.pop(client_id, None)
        self.state_dirty = True

    def update_input(self, client_id: str, keys: Dict[str, bool]) -> None:
        normalized = {
            "up": bool(keys.get("up")),
            "down": bool(keys.get("down")),
            "left": bool(keys.get("left")),
            "right": bool(keys.get("right")),
        }
        self.input_states[client_id] = normalized

    async def broadcast(self, payload: Dict):
        # 全クライアントへメッセージを送信
        print("Broadcasting:", payload)
        serialized = json.dumps(payload)
        for connection in list(self.active_connections.values()):
            await connection.send_text(serialized)
        self.state_dirty = False

    async def step(self):
        state_changed = False
        for client_id, state in list(self.game_state.players.items()):
            keys = self.input_states.get(client_id)
            if not keys:
                continue

            dx = int(keys.get("right", False)) - int(keys.get("left", False))
            dy = int(keys.get("down", False)) - int(keys.get("up", False))

            if dx == 0 and dy == 0:
                continue

            new_x = max(0, min(state.x + dx * PLAYER_SPEED, WORLD_WIDTH))
            new_y = max(0, min(state.y + dy * PLAYER_SPEED, WORLD_HEIGHT))

            if new_x != state.x or new_y != state.y:
                state.x = new_x
                state.y = new_y
                state_changed = True

        if state_changed or self.state_dirty:
            await self.broadcast({"type": "update", "state": self.game_state.model_dump()})

    # 特定のクライアントへメッセージを送信するメソッドなども必要になる

manager = ConnectionManager()

@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    await manager.connect(client_id, websocket)
    try:
        # 接続確立時に現在のゲーム状態を新規プレイヤーに送信する
        # （JSONシリアライズして送信）
        await websocket.send_json({"type": "init", "state": manager.game_state.model_dump()})
        
        while True:
            # クライアントからのメッセージ（プレイヤーの操作など）を受信
            data = await websocket.receive_json()
            # ここでゲームロジックを処理し、game_stateを更新する
            
            # 例: プレイヤーの移動
            if data.get("type") == "move":
                manager.update_input(client_id, data.get("keys", {}))

    except WebSocketDisconnect:
        manager.disconnect(websocket)
        # プレイヤーが退出したことを全クライアントに通知するブロードキャスト
        if manager.game_state:
            await manager.broadcast({"type": "update", "state": manager.game_state.model_dump()})


async def game_loop():
    tick_interval = 1 / GAME_TICK_RATE
    while True:
        await manager.step()
        await asyncio.sleep(tick_interval)


@app.on_event("startup")
async def on_startup():
    app.state.game_loop_task = asyncio.create_task(game_loop())


@app.on_event("shutdown")
async def on_shutdown():
    task = getattr(app.state, "game_loop_task", None)
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def run() -> None:
    uvicorn.run("main:app", host="0.0.0.0", port=8080)


if __name__ == "__main__":
    run()