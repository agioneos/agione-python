"""Hand out short-lived client secrets to your web or mobile app.

    pip install agione fastapi uvicorn
    AGIONE_API_KEY=sk-agione-... uvicorn client_secret_server:app

Your app calls POST /session, gets {"client_secret": "ek_...", ...} and
connects to wss://realtime.agioneos.com/v1/realtime with it as the bearer
token. Your long-lived key never leaves this server.
"""

import agione
from fastapi import FastAPI

app = FastAPI()


@app.post("/session")
async def session(user_id: str = "anonymous"):
    # Authenticate your own user here before minting a secret.
    secret = await agione.acreate_client_secret(
        model="core",
        instructions="You are a helpful assistant.",
        expires_in=600,
        safety_identifier=user_id,
    )
    return {"client_secret": secret.value, "expires_at": secret.expires_at, "model": "agione-realtime-1-core"}
