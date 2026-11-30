"""Where a medicine's active ingredient (salt) came from, and how sure we are.

The saved text lives in medicines.salt_source. Nothing here touches the safety rules: a medicine with no salt is
never treated as checked (see safety.run_safety_check). This only tells the person how far to trust a saved salt.

  brand_verified  brand-list row whose source is a manufacturer or official page
  brand_draft     brand-list row that is still a draft (retailer data, not yet checked against an official page)
  generic         the medicine was written as an ingredient name ('Metformin 500')
  patient         typed, corrected or confirmed by the person
  (empty)         no salt, or a record saved before this field existed
"""
from typing import Optional

BRAND_VERIFIED, BRAND_DRAFT, GENERIC, PATIENT = "brand_verified", "brand_draft", "generic", "patient"

NOT_VERIFIED_LABEL = "Ingredient not verified"

STATES = {
    "manufacturer_official": ("verified", "Official manufacturer composition; check the exact pack"),
    "rxnorm_authoritative": ("verified", "Authoritative RxNorm product record; check your pack"),
    "prescription_written": ("patient_confirmed", "Read from the prescription; requires your review"),
    BRAND_VERIFIED: ("verified", "Verified in the brand list"),
    GENERIC: ("verified", "Named as an ingredient on the prescription"),
    PATIENT: ("patient_confirmed", "Entered or confirmed by you"),
    BRAND_DRAFT: ("suggested", "Suggested from an unverified brand list. Please check it against the pack"),
}


def status_of(salt_name: Optional[str], salt_source: Optional[str]) -> tuple:
    """(code, label). No salt, or a salt of unknown origin, is 'Ingredient not verified'."""
    if not (salt_name or "").strip():
        return "not_verified", NOT_VERIFIED_LABEL
    return STATES.get(salt_source or "", ("not_verified", NOT_VERIFIED_LABEL + ". Please check it against the pack"))
