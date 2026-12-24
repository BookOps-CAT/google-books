import csv
import datetime
from pathlib import Path
import re
from typing import Optional, Union
import warnings

from .errors import FileNameError, GoogleBooksToolError


def save2csv(dst_fh, delimiter, row):
    """
    Appends a list with data to a dst_fh csv
    args:
        dst_fh: str, output file
        row: list, list of values to write in a row
    """

    with open(dst_fh, "a", encoding="utf-8") as csvfile:
        out = csv.writer(
            csvfile,
            delimiter=delimiter,
            lineterminator="\n",
            quotechar="@",
            quoting=csv.QUOTE_MINIMAL,
        )
        try:
            out.writerow(row)
        except UnicodeEncodeError:
            warnings.warn(f"Could not write `{row[0]}` to {dst_fh}")


def get_directory(dir_parent: Union[str, Path], dir_name: str) -> Path:
    dir_path = Path(dir_parent).joinpath(dir_name)
    try:
        dir_path.mkdir()
    except FileExistsError:
        pass
    return dir_path


def fh_date(fh: Union[str, Path]) -> Optional[str]:
    """
    Determines date element in the given file name

    Args:
        fh: str, file handle
    """
    if isinstance(fh, str):
        fh_path = Path(fh)
    fh_name = fh_path.stem
    pattern = re.compile(r"(\D)(\d{8})(\D|$)")
    match = re.search(pattern, fh_name)
    if match:
        return match.group(2)
    else:
        # handling of the Google candidate list naming convention
        pattern = re.compile(r"^(.*-)(\d{4}-\d{2}-\d{2})(_.*)$")
        match = re.search(pattern, fh_name)
        if match:
            return match.group(2).replace("-", "")
        else:
            return None


def shipment_date_obj(shipment_date: str) -> datetime.date:
    """
    Converts YYYYMMDD/YYMMDD string into `datetime.date` instance

    Args:
        shipment_date: shipments date as a str in 'YYYYMMDD' or 'YYMMDD' format

    Returns:
        `datetime.date` instance
    """
    try:
        if len(shipment_date) == 8:
            return datetime.datetime.strptime(shipment_date, "%Y%m%d").date()
        elif len(shipment_date) == 6:
            return datetime.datetime.strptime(shipment_date, "%y%m%d").date()
        else:
            raise ValueError
    except (TypeError, ValueError):
        raise FileNameError(
            "Given file handle has incorrectly coded date. Format should be: "
            "YYYYMMDD."
        )


def get_hathi_file(
    parent_dir: str, shipment_date: datetime.date, mat_source: str, report_type: str
) -> Path:
    """
    Determines path to the Hathi report.

    Args:
        shipment_date:      which corresponds to
                            files/shipments/YYYY-MM-DD directory
        mat_source:         source of the material (e.g. onsite, recap)
        report_type:        type of the report: txt or xml
    """
    pattern = re.compile(r"^nyp_\d{8}_google_(onsite|recap)_.{13}\.(txt|xml)$")
    shipment_folder = Path(f"{parent_dir}/{shipment_date:%Y-%m-%d}_{mat_source}/")
    for file in shipment_folder.glob(f"*.{report_type}"):
        if re.search(pattern, file.name):
            return file
    else:
        raise GoogleBooksToolError(
            f"Error. No Hathi report was found in given directory ({shipment_folder})."
        )


def timestamp_str2date(timestamp: str) -> datetime.date:
    """
    Converts timestamp string to `datetime.date` instance

    Args:
        timestamp:      timestamp str in the following format: YYYY/MM/DD HH:MM

    Returns:
        `datetime.date` instance
    """
    try:
        return datetime.datetime.strptime(timestamp, "%Y/%m/%d %H:%M").date()
    except (TypeError, ValueError):
        raise GoogleBooksToolError(
            f"Error. Encountered invalid timestamp: `{timestamp}`."
        )
