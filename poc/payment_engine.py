from datetime import datetime, timedelta
import os
import psycopg

DB_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgresdb@localhost:5432/technical_test")

def init_db(conn: psycopg.Connection, initial_balance: int) -> None:
  with conn.cursor() as cur:
    cur.execute("""
            DROP TABLE IF EXISTS bank_attempts, payments, treasury;
            CREATE TABLE treasury (id INT PRIMARY KEY, balance BIGINT NOT NULL);
            CREATE TABLE payments (
                compra_id TEXT PRIMARY KEY,
                asociado_id TEXT NOT NULL,
                valor_bruto BIGINT NOT NULL,
                embargo_valor BIGINT NOT NULL,
                credito_valor BIGINT NOT NULL,
                valor_neto BIGINT NOT NULL,
                medio_pago TEXT NOT NULL,
                estado TEXT NOT NULL,
                referencia TEXT NOT NULL,
                fecha_firma TIMESTAMP NOT NULL
            );
            CREATE TABLE bank_attempts (
                id SERIAL PRIMARY KEY,
                compra_id TEXT REFERENCES payments(compra_id),
                metodo TEXT NOT NULL,
                respuesta TEXT NOT NULL,
                momento TIMESTAMP NOT NULL
            );
        """)
    cur.execute("INSERT INTO treasury VALUES (1, %s)", (initial_balance,))
  conn.commit()

class PaymentProcessor:
    def __init__(self, conn: psycopg.Connection, cartera_mock, bank_mock) -> None:
        self.conn = conn
        self.cartera = cartera_mock
        self.bank = bank_mock

    def close_and_pay(self, compra: dict, now: datetime) -> dict:
        cid = compra["id"]
        with self.conn.cursor() as cur:
            # 1. Idempotencia: si la compra ya fue cerrada (ej. reenvío C8), devolver estado actual
            cur.execute("SELECT estado, valor_neto FROM payments WHERE compra_id = %s", (cid,))
            existing = cur.fetchone()
            if existing:
                return {"compra_id": cid, "estado": existing[0], "valor_neto": existing[1]}

            # 2. Deducciones vigentes en Cartera antes de la firma
            ded = self.cartera.get_deductions(compra["documento"], now)
            bruto = compra["valor"]
            embargo = int(round(bruto * (ded["embargo_pct"] / 100)))
            credito = min(ded["saldo_vencido"], int(round(bruto * 0.30)))
            neto = bruto - embargo - credito

            # 3. Decisión inicial: sin cuenta validada o neto <= 0
            if neto <= 0:
                medio_pago, estado = "NINGUNO", "PAGADA"
            elif not compra["cuenta_validada"]:
                medio_pago, estado = "CHEQUE", "CHEQUE"
            else:
                medio_pago, estado = "TRANSFERENCIA", "PENDIENTE"

            ref = f"REF-{cid}"
            cur.execute(
                "INSERT INTO payments VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (cid, compra["asociado"], bruto, embargo, credito, neto, medio_pago, estado, ref, now),
            )
            if estado == "PENDIENTE":
                self._process_transfer(cur, cid, compra["cuenta_id"], neto, ref, now)
                if credito > 0:
                    self.cartera.apply_credit_discount(compra["documento"], credito)

        self.conn.commit()
        with self.conn.cursor() as cur:
            cur.execute("SELECT estado, valor_neto FROM payments WHERE compra_id = %s", (cid,))
            row = cur.fetchone()
            return {"compra_id": cid, "estado": row[0], "valor_neto": row[1]}

    def _process_transfer(self, cur, cid: str, account: str, neto: int, ref: str, now: datetime) -> None:
        if (now - now) > timedelta(minutes=15):
            cur.execute("UPDATE payments SET estado = 'CHEQUE' WHERE compra_id = %s", (cid,))
            return

        # Verificar saldo recaudador antes de llamar al banco (evita bloqueo del canal)
        cur.execute("SELECT balance FROM treasury WHERE id = 1 FOR UPDATE")
        balance = cur.fetchone()[0]
        if balance < neto:
            cur.execute("UPDATE payments SET estado = 'CHEQUE' WHERE compra_id = %s", (cid,))
            return

        resp = self.bank.post_transfer(ref, account, neto, now)
        cur.execute("INSERT INTO bank_attempts (compra_id, metodo, respuesta, momento) VALUES (%s,'POST',%s,%s)", (cid, resp, now))

        if resp == "EXITOSA":
            cur.execute("UPDATE treasury SET balance = balance - %s WHERE id = 1", (neto,))
            cur.execute("UPDATE payments SET estado = 'PAGADA' WHERE compra_id = %s", (cid,))
        elif resp == "TIMEOUT":
            # Consulta GET sin duplicar POST (espera hasta 5 min según comportamiento banco)
            check_time = now + timedelta(minutes=4)
            get_resp = self.bank.get_transfer(ref, check_time)
            cur.execute("INSERT INTO bank_attempts (compra_id, metodo, respuesta, momento) VALUES (%s,'GET',%s,%s)", (cid, get_resp, check_time))
            if get_resp == "EXITOSA":
                cur.execute("UPDATE treasury SET balance = balance - %s WHERE id = 1", (neto,))
                cur.execute("UPDATE payments SET estado = 'PAGADA' WHERE compra_id = %s", (cid,))
            else:
                # Si tras verificación sigue NO_ENCONTRADA y vence ventana de 15 min -> CHEQUE
                cur.execute("UPDATE payments SET estado = 'CHEQUE' WHERE compra_id = %s", (cid,))
        else:
            cur.execute("UPDATE payments SET estado = 'CHEQUE' WHERE compra_id = %s", (cid,))
