from app.db.session import SessionLocal
from app.services.sla_notification_service import generate_sla_notifications


def main() -> dict[str, int | bool]:
    with SessionLocal() as db:
        result = generate_sla_notifications(db)

    print(
        "FlowDesk SLA scan completed: "
        f"evaluated_tickets={result['evaluated_tickets']}, "
        f"candidate_events={result['candidate_events']}, "
        f"created_notifications={result['created_notifications']}"
    )
    return result


if __name__ == "__main__":
    main()
