from datetime import datetime
import psycopg
from payment_engine import DB_URL, PaymentProcessor, init_db

class FakeCartera:
    def __init__(self) -> None:
        self.credit = {"4567021": 1_900_000}

    def get_deductions(self, doc: str, now: datetime) -> dict:
        embargo = 25 if (doc == "25097310" and now >= datetime(2026, 11, 20, 10, 12)) else 0
        return {"embargo_pct": embargo, "saldo_vencido": self.credit.get(doc, 0)}

    def apply_credit_discount(self, doc: str, amount: int) -> None:
        self.credit[doc] = max(0, self.credit.get(doc, 0) - amount)

class FakeBank:
    def __init__(self) -> None:
        self.post_calls: list[str] = []

    def post_transfer(self, ref: str, account: str, amount: int, now: datetime) -> str:
        self.post_calls.append(ref)
        if ref in ("REF-C1", "REF-C4", "REF-C5", "REF-C7", "REF-C8"):
            return "EXITOSA"
        if ref in ("REF-C2", "REF-C6"):
            return "TIMEOUT"
        return "RECHAZADA"

    def get_transfer(self, ref: str, now: datetime) -> str:
        if ref == "REF-C2" and now >= datetime(2026, 11, 20, 9, 23, 30):
            return "EXITOSA"
        return "NO_ENCONTRADA"

def test_end_to_end_c1_to_c8():
    with psycopg.connect(DB_URL) as conn:
        init_db(conn, initial_balance=25_000_000)
        bank = FakeBank()
        proc = PaymentProcessor(conn, FakeCartera(), bank)

        compras = [
            ("09:05:10", {"id": "C1", "asociado": "S1", "documento": "24330118", "cuenta_id": "****4410", "cuenta_validada": True, "valor": 4_180_000}),
            ("09:20:44", {"id": "C2", "asociado": "S2", "documento": "75082234", "cuenta_id": "****1187", "cuenta_validada": True, "valor": 3_620_000}),
            ("09:41:02", {"id": "C3", "asociado": "S3", "documento": "30289771", "cuenta_id": "PEND", "cuenta_validada": False, "valor": 2_950_000}),
            ("10:21:15", {"id": "C4", "asociado": "S5", "documento": "4567021", "cuenta_id": "****6675", "cuenta_validada": True, "valor": 5_130_000}),
            ("10:40:26", {"id": "C5", "asociado": "S4", "documento": "25097310", "cuenta_id": "****9032", "cuenta_validada": True, "valor": 4_000_000}),
            ("11:02:00", {"id": "C6", "asociado": "S2", "documento": "75082234", "cuenta_id": "****1187", "cuenta_validada": True, "valor": 6_900_000}),
            ("11:30:37", {"id": "C7", "asociado": "S1", "documento": "24330118", "cuenta_id": "****4410", "cuenta_validada": True, "valor": 9_500_000}),
            ("11:52:03", {"id": "C8", "asociado": "S5", "documento": "4567021", "cuenta_id": "****6675", "cuenta_validada": True, "valor": 2_000_000}),
        ]

        results = {}
        for time_str, data in compras:
            ts = datetime.strptime(f"2026-11-20 {time_str}", "%Y-%m-%d %H:%M:%S")
            results[data["id"]] = proc.close_and_pay(data, ts)

        # C8 reenviada 2 segundos después por falla de red hacia la otra VM -> Idempotente
        dup_c8 = proc.close_and_pay(compras[-1][1], datetime(2026, 11, 20, 11, 52, 5))

        assert results["C1"] == {"compra_id": "C1", "estado": "PAGADA", "valor_neto": 4_180_000}
        assert results["C2"] == {"compra_id": "C2", "estado": "PAGADA", "valor_neto": 3_620_000}
        assert results["C3"] == {"compra_id": "C3", "estado": "CHEQUE", "valor_neto": 2_950_000}
        assert results["C4"] == {"compra_id": "C4", "estado": "PAGADA", "valor_neto": 3_591_000}
        assert results["C5"] == {"compra_id": "C5", "estado": "PAGADA", "valor_neto": 3_000_000}
        assert results["C6"] == {"compra_id": "C6", "estado": "CHEQUE", "valor_neto": 6_900_000}
        assert results["C7"] == {"compra_id": "C7", "estado": "PAGADA", "valor_neto": 9_500_000}
        assert results["C8"] == {"compra_id": "C8", "estado": "CHEQUE", "valor_neto": 1_639_000}
        assert dup_c8 == results["C8"]
        assert "REF-C8" not in bank.post_calls  # Protege el canal bancario de rechazo por fondos
        assert bank.post_calls.count("REF-C1") == 1
