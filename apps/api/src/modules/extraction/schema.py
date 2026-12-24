"""Fields of one customs declaration (moved unchanged from the v5 extraction node)."""

from pydantic import BaseModel, Field


class CEISAFields(BaseModel):
    # Importer / Consignee
    importer_name: str | None = Field(description="Name of importing company (consignee)")
    importer_npwp: str | None = Field(description="NPWP tax ID, 15-16 digits, explicitly labeled NPWP")
    importer_address: str | None = Field(description="Address of importer/consignee")
    # Shipper / Exporter
    exporter_name: str | None = Field(description="Name of exporting company (shipper)")
    exporter_address: str | None = Field(description="Address of exporter/shipper")
    # B/L and document references
    bl_number: str | None = Field(description="Bill of Lading number")
    bl_date: str | None = Field(description="Date of B/L issue")
    # Vessel and voyage
    vessel_name: str | None = Field(description="Name of the ocean vessel")
    voyage_number: str | None = Field(description="Voyage number")
    # Ports
    port_of_loading: str | None = Field(description="Port of loading (departure)")
    port_of_discharge: str | None = Field(description="Port of discharge (destination)")
    # Cargo
    total_packages: int | None = Field(description="Total number of packages/koli across ALL containers")
    gross_weight: float | None = Field(description="Total gross weight in KGS/KGM")
    # Container numbers (as a comma-separated string)
    container_numbers: str | None = Field(description="Container numbers, comma-separated")
    description_of_goods: str | None = Field(description="General description of goods")
    hs_code: str | None = Field(description="HS/BTKI tariff code exactly as printed, do not pad or correct")
    # Commercial values (usually from Invoice, may be absent in B/L)
    cif_value: float | None = Field(description="Total CIF value")
    fob_value: float | None = Field(description="Total FOB value")
    freight_value: float | None = Field(description="Freight value")
    insurance_value: float | None = Field(description="Insurance value")
    currency: str | None = Field(description="Currency code (e.g. USD, IDR)")
    importer_nib: str | None = Field(description="Importer NIB business ID exactly as printed")
    # Incoterms
    incoterms: str | None = Field(description="Incoterms (e.g. FOB, CIF, CFR)")
    freight_terms: str | None = Field(description="Freight terms (PREPAID or COLLECT)")
