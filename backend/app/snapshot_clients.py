"""Predict paying clients using the current first-act snapshot values."""

from app.act_one_schemas import ActOneSnapshot
from app.paying_clients import PayingClients, calculate_paying_clients


def predict_paying_clients(
    snapshot: ActOneSnapshot, seo_clients: int, advertising_clients: int
) -> PayingClients:
    """Apply the existing client formula without changing the snapshot."""
    return calculate_paying_clients(
        clients_at_start=snapshot.clients,
        seo_clients=seo_clients,
        advertising_clients=advertising_clients,
        retention=snapshot.metrics.retention.value,
        virality=snapshot.metrics.virality.value,
        payment_conversion=snapshot.metrics.payment_conversion.value,
    )
