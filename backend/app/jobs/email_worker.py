from app.db.session import SessionLocal
from app.services.email_outbox_service import process_email_outbox


def main() -> dict[str, int | bool]:
    with SessionLocal() as db:
        result = process_email_outbox(db)

    print(
        "FlowDesk email worker: "
        f"smtp_configured={result['smtp_configured']}, "
        f"processed={result['processed']}, "
        f"sent={result['sent']}, "
        f"failed={result['failed']}, "
        f"pending={result['pending']}"
    )
    return result


if __name__ == "__main__":
    main()
