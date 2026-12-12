import os
import tempfile
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, Text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker, declarative_base

# Write SQLite to the OS temp directory (/tmp on Streamlit Cloud) so it is always writable
DB_PATH = os.path.join(tempfile.gettempdir(), "zamp_ap.db")
DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    is_approved = Column(Boolean, default=True)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, index=True)
    po_number = Column(String, unique=True, index=True)
    vendor_name = Column(String, index=True)
    total_amount = Column(Float)
    billed_amount = Column(Float, default=0.0)
    status = Column(String, default="OPEN")


class InvoiceRecord(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String, index=True)
    vendor_name = Column(String, index=True)
    invoice_date = Column(String, nullable=True)
    po_number = Column(String, nullable=True)
    total_amount = Column(Float, nullable=True)
    decision = Column(String)
    summary = Column(String)
    trace_json = Column(Text)


def init_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Vendor).count() == 0:
            sample_vendors = [
                Vendor(name="Acme Cloud Services", is_approved=True),
                Vendor(name="Global Logistics Ltd", is_approved=True),
                Vendor(name="Apex Office Supplies", is_approved=True),
                Vendor(name="Shady Consulting LLC", is_approved=False),
            ]
            db.add_all(sample_vendors)

            sample_pos = [
                PurchaseOrder(po_number="PO-1001", vendor_name="Acme Cloud Services", total_amount=10000.0, billed_amount=0.0),
                PurchaseOrder(po_number="PO-1002", vendor_name="Global Logistics Ltd", total_amount=10000.0, billed_amount=6000.0),
                PurchaseOrder(po_number="PO-1003", vendor_name="Apex Office Supplies", total_amount=5000.0, billed_amount=0.0),
            ]
            db.add_all(sample_pos)
            db.commit()
    except IntegrityError:
        db.rollback()
    finally:
        db.close()
        