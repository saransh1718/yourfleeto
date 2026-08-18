from fleet_ai import (
    normalize_reg,
    extract_registration,
    wants_pdf,
    looks_like_document_pack,
    report_kind,
    build_fleet_report_pdf,
)


def test_registration_extraction():
    assert normalize_reg("mh 12 ab 1234") == "MH12AB1234"
    assert extract_registration("show me MH 12 AB 1234") == "MH12AB1234"


def test_report_intents():
    assert wants_pdf("make a PDF of my fleet")
    assert looks_like_document_pack("give me all documents of MH12AB1234")
    assert report_kind("show fuel spend") == "fuel"
    assert report_kind("which trucks are profitable") == "finance"
    assert report_kind("expired insurance report") == "compliance"


def test_report_pdf_renders():
    context = {
        "fleet": {"truck_count": 1},
        "data": {
            "trucks": [{"reg_number": "MH12AB1234", "status": "active", "make": "Tata", "model": "Signa"}]
        },
    }
    pdf = build_fleet_report_pdf("Fleet Report", "One active truck.", context, "fleet")
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 500
