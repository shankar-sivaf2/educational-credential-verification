from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_chain
from app.blockchain.contract_service import ChainClient
from app.core.database import get_db
from app.utils.links import base_url_is_local, public_base_url

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Session = Depends(get_db), chain: ChainClient = Depends(get_chain)):
    try:
        db.execute(text("SELECT 1"))
        database_ok = True
    except Exception:  # noqa: BLE001
        database_ok = False

    blockchain = chain.health()
    all_ok = database_ok and blockchain["connected"]
    return {
        "status": "ok" if all_ok else "degraded",
        "service": "backend",
        "database": {"connected": database_ok},
        "blockchain": blockchain,
        "verification_link": {
            "base_url": public_base_url(),
            # True means QR codes point at this computer only: a phone cannot open them.
            "only_works_on_this_computer": base_url_is_local(),
        },
    }
