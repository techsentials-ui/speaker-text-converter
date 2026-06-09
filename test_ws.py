from websockets.sync.client import connect

url = "wss://api.deepgram.com/v1/listen?model=nova-2&encoding=linear16&sample_rate=16000&channels=1"
headers = {"Authorization": "Token eba01b2374fab2cca3c4f586a0524aeb178bd140"}

try:
    ws = connect(url, additional_headers=headers, open_timeout=30)
    print("SYNC client: SUCCESS")
    ws.close()
except Exception as e:
    print(f"SYNC client: FAILED — {e}")

import asyncio
import websockets

async def test():
    async with websockets.connect(url, additional_headers=headers) as ws:
        print("ASYNC client: SUCCESS")

asyncio.run(test())