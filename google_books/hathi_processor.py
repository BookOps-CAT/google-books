from collections import Counter
import csv
import datetime
import os
from pathlib import Path
import re

from google_books.marc_manipulator import marcxml_reader, save2marcxml
from google_books.utils import (
    save2csv,
    shipment_date_obj,
    timestamp_str2date,
    get_hathi_file,
)

from google_books.errors import GoogleBooksToolError


def available_for_download(row: list[str]) -> bool:
    """
    Checks if the item is marked as NOT_AVAILABLE_FOR_DOWNLOAD in the GRIN report.
    These items are scannable (value true), but there  was opt-out post-scan.
    """
    if "NOT_AVAILABLE_FOR_DOWNLOAD" in row[2]:
        return False
    else:
        return True


def clean_metadata_for_hathi_submission(
    shipment_date: str, mat_source: str
) -> tuple[int, int, int]:
    """
    Using GRIN's not scanned report removes from a given metadata file records
    that include rejected for digitization items (barcodes).

    Args:
        shipment_date:      date in the format YYYYMMDD
        mat_source:         source of the material (e.g. onsite, recap)

    Returns:
        tuple with number of saved records, number of rejected records, and file size
    """
    date = shipment_date_obj(shipment_date)
    marcxml = get_marcxml(date, mat_source)
    grin_report = get_grin_report(date, mat_source)
    out = get_hathi_meta_destination(date, mat_source)

    rejected_barcodes = google_reconciliation_to_barcodes_lst(grin_report)
    rejected_count = 0
    bibs = marcxml_reader(str(marcxml))

    bibs2keep = []
    for bib in bibs:
        for field in bib.get_fields("945"):
            try:
                barcode = field.get("i").strip()
                if barcode not in rejected_barcodes:
                    bibs2keep.append(bib)
                else:
                    rejected_count += 1
            except AttributeError:
                continue

    save2marcxml(out, bibs2keep)
    return (len(bibs2keep), rejected_count, os.path.getsize(out))


def find_bibno(line: str) -> str:
    """Extracts Sierra bib # from the report"""
    bibno_idx = line.find(".b")
    if bibno_idx >= 0:
        bibno = line[bibno_idx + 1 : bibno_idx + 11]  # noqa: E203
    else:
        raise ValueError(f"Invalid Sierra bib # encountered. Line: {line}")
    return bibno


def find_cid(line: str) -> str:
    """Extracts Hathi cid from the report"""
    cid = line[-10:].strip()
    if not cid.isdigit():
        raise ValueError("Invalid Hathi CID encountered.")
    return cid


def find_err_msg(line: str) -> str:
    """Extracts error message given in Zephir report"""
    if line.startswith("ERROR"):
        err_idx = line.find("): ")
        return line[err_idx + 3 :].strip()  # noqa: E203
    else:
        return ""


def get_checkin_range(values: set) -> tuple[datetime.date, datetime.date]:
    """
    Determines check-in date range in exported GRIN report.

    Args:
        values:         set of strings
    """
    return (min(values), max(values))


def google_reconciliation_to_barcodes_lst(fh: Path) -> list[str]:
    """
    Parses GRIN report of not scanned by Google items and returns a list.
    The list is deduped.

    Args:
        fh:             path to google reconciliation report

    Returns:
        A list of rejected barcodes
    """
    barcodes = set()
    grin_codes = []
    checkin_dates = set()
    with fh.open() as report:
        reader = csv.reader(report, delimiter="\t")
        next(reader)
        for row in reader:
            if not available_for_download(row) or not scannable(row):
                barcodes.add(row[0].strip())
            grin_codes.append((row[4]))
            checkin_dates.add(timestamp_str2date(row[1]))

    c = Counter(grin_codes)
    checkin_start, checkin_end = get_checkin_range(checkin_dates)
    print(
        f"Most common scanning problems during period from {checkin_start} to "
        f"{checkin_end} (total not scanned={len(barcodes)}):"
    )
    for v, n in c.most_common():
        print(f"{v} = {n}")
    return sorted(list(barcodes))


def get_hathi_meta_destination(shipment_date: datetime.date, mat_source: str) -> Path:
    """
    Creates path to output file for HathiTrust metadata.

    Args:
        shipment_date:      date string (YYYYMMDD format) which corresponds to
                            files/shipments/YYYY-MM-DD directory
        mat_source:         source of the material (e.g. onsite, recap)
    """
    return Path(
        f"files/shipments/{shipment_date:%Y-%m-%d}_{mat_source}/"
        f"nyp_{shipment_date:%Y%m%d}_google_{mat_source}.xml"
    )


def get_marcxml(shipment_date: datetime.date, mat_source: str) -> Path:
    """
    Returns path to source MARCXML file to be used for submission to Hathi.

    Args:
        shipment_date:      date string (YYYYMMDD format) which corresponds to
                            files/shipments/YYYY-MM-DD directory
        mat_source:         source of the material (e.g. onsite, recap)
    """
    marcxml_onsite_path = Path(
        f"files/shipments/{shipment_date:%Y-%m-%d}_{mat_source}/"
        f"NYPL_{shipment_date:%Y%m%d}.xml"
    )
    marcxml_recap_path = Path(
        f"files/shipments/{shipment_date:%Y-%m-%d}_{mat_source}/"
        f"NYPL_{shipment_date:%Y%m%d}ReCAP.xml"
    )

    if marcxml_onsite_path.exists():
        return marcxml_onsite_path
    elif marcxml_recap_path.exists():
        return marcxml_recap_path
    else:
        raise GoogleBooksToolError(
            "Error. No MARCXML file was found in given directory."
        )


def get_grin_report(shipment_date: datetime.date, mat_source: str) -> Path:
    """
    Determines path to the grin report.

    Args:
        shipment_date:      which corresponds to
                            files/shipments/YYYY-MM-DD directory
        mat_source:         source of the material (e.g. onsite, recap)
    """
    return Path(f"files/shipments/{shipment_date:%Y-%m-%d}_{mat_source}/_query.txt")


def parse_hathi_processing_report(
    date: datetime.date,
    mat_source: str,
    success_fh: Path,
    invalid_oclc_fh: Path,
    missing_oclc_fh: Path,
    error_fh: Path,
) -> tuple[int, int, int, int]:
    """
    Parses Hathi job report and filters the results into three separate
    files: hathi-success.csv, hathi-unspecified-oclc.csv, hathi-missing-oclc.csv.

    Args:
        date:               shipment date as `datetime.date` instance
        mat_source:         source of the material (e.g. onsite, recap)
        success_fh:         path for success report
        invalid_oclc_fh:    path for invalid location of OCLC # report
        missing_oclc_fh:    path for missing OCLC # report
        error_fh:           path for error report

    Returns:
        report statistics as tuple: success, invalid OCLC location, missing OCLC #,
        and errors
    """
    success_count = 0
    invalid_oclc_loc = set()
    invalid_oclc_count = 0
    missing_oclc = set()
    missing_oclc_count = 0
    error_bibs = set()
    error_count = 0

    source_fh = get_hathi_file(date, mat_source, "txt")
    with open(source_fh, "r") as file:
        for line in file.readlines():
            if "new cid =" in line:
                cid = find_cid(line)
                save2csv(success_fh, ",", [cid])
                success_count += 1
            elif line.startswith("WARNING: .b"):
                bibno = find_bibno(line)
                if "OCLC number found in unspecified 035$" in line:
                    invalid_oclc_count += 1
                    invalid_oclc_loc.add(bibno)
                elif "no OCLC number in record" in line:
                    missing_oclc_count += 1
                    missing_oclc.add(bibno)
            elif line.startswith("ERROR"):
                error_count += 1
                bibno = find_bibno(line)
                err_msg = find_err_msg(line)
                error_bibs.add((bibno, err_msg))

    # save results
    data = list(invalid_oclc_loc)
    with invalid_oclc_fh.open("w", newline="\n") as inv_fh:
        writer = csv.writer(inv_fh)
        for bibno in sorted(data):
            writer.writerow([bibno])

    data = list(missing_oclc)
    with missing_oclc_fh.open("w", newline="\n") as mis_fh:
        writer = csv.writer(mis_fh)
        for bibno in sorted(data):
            writer.writerow([bibno])

    data = list(error_bibs)
    with error_fh.open("w", newline="\n") as err_fh:
        writer = csv.writer(err_fh)
        for row in sorted(data):
            writer.writerow(
                [
                    row[0],
                    f"{date}",
                    "Zephir validation",
                    f"nyp_{date}_google_{mat_source}.xml",
                    row[1],
                    "NO",
                ]
            )

    return (success_count, len(invalid_oclc_loc), len(missing_oclc), len(error_bibs))


def scannable(row: list[str]) -> bool:
    """
    Checks the value of the "Scannable" column in the GRIN report."""
    if "true" in row[5]:
        return True
    else:
        return False
