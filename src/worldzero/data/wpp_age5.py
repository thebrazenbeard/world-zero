"""WPP 2024 five-year age/sex population ingestion for V0 cohorts."""

from __future__ import annotations

import csv
import gzip
import io
import math
from collections import defaultdict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from worldzero.regions.definitions import RegionSet
from worldzero.sectors.demography import AgeCohort

if TYPE_CHECKING:
    from worldzero.regions.mapping import RegionMappingManifest

from .cohorts import AgeCohortManifest
from .manifests import DatasetAdmissionStatus, DatasetManifest
from .observations import ObservationClass, ObservationLineage
from .wpp2024 import classify_wpp2024_year

WPP2024_AGE5_FIELDS = (
    "SortOrder",
    "LocID",
    "Notes",
    "ISO3_code",
    "ISO2_code",
    "SDMX_code",
    "LocTypeID",
    "LocTypeName",
    "ParentID",
    "Location",
    "VarID",
    "Variant",
    "Time",
    "MidPeriod",
    "AgeGrp",
    "AgeGrpStart",
    "AgeGrpSpan",
    "PopMale",
    "PopFemale",
    "PopTotal",
)

WPP2024_AGE5_VARIANT = "Medium"
COHORT_POPULATION_CSV_FIELDS = (
    "region_id",
    "year",
    "cohort_id",
    "population_persons",
    "source_observation_class",
    "observation_class",
    "validation_eligible",
)


@contextmanager
def _reader(path: Path) -> Iterator[csv.DictReader]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != WPP2024_AGE5_FIELDS:
            raise ValueError("WPP age5 CSV schema does not match frozen contract")
        yield reader


@contextmanager
def _reader_bytes(payload: bytes) -> Iterator[csv.DictReader]:
    with (
        gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as compressed,
        io.TextIOWrapper(
            compressed,
            encoding="utf-8-sig",
            newline="",
        ) as handle,
    ):
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != WPP2024_AGE5_FIELDS:
            raise ValueError("WPP age5 CSV schema does not match frozen contract")
        yield reader


@dataclass(frozen=True, slots=True)
class WPPAge5Inspection:
    total_rows: int
    country_area_locations: int
    minimum_year: int
    maximum_year: int
    age_groups: tuple[str, ...]
    variants: tuple[str, ...]
    country_rows_2023: int
    country_rows_2026: int


def inspect_wpp_age5(path: Path) -> WPPAge5Inspection:
    total_rows = 0
    countries: set[str] = set()
    years: set[int] = set()
    ages: set[str] = set()
    variants: set[str] = set()
    year_counts = {2023: 0, 2026: 0}
    with _reader(path) as reader:
        for row in reader:
            total_rows += 1
            years.add(int(row["Time"]))
            ages.add(row["AgeGrp"])
            variants.add(row["Variant"])
            if row["ISO3_code"]:
                countries.add(row["ISO3_code"])
                year = int(row["Time"])
                if year in year_counts:
                    year_counts[year] += 1
    return WPPAge5Inspection(
        total_rows=total_rows,
        country_area_locations=len(countries),
        minimum_year=min(years),
        maximum_year=max(years),
        age_groups=tuple(sorted(ages, key=_age_group_sort_key)),
        variants=tuple(sorted(variants)),
        country_rows_2023=year_counts[2023],
        country_rows_2026=year_counts[2026],
    )


def _age_group_sort_key(label: str) -> int:
    if label == "100+":
        return 100
    return int(label.split("-", maxsplit=1)[0])


def validate_wpp_age5_mapping_compatibility(
    *,
    mapping_source_manifest: DatasetManifest,
    age5_manifest: DatasetManifest,
    region_mapping: RegionMappingManifest,
) -> None:
    """Validate governed reuse of the WPP ParentID mapping on the age5 source."""

    if mapping_source_manifest.admission_status is not DatasetAdmissionStatus.ADMITTED:
        raise ValueError("region-mapping source manifest must be ADMITTED")
    if age5_manifest.admission_status is not DatasetAdmissionStatus.ADMITTED:
        raise ValueError("WPP age5 source manifest must be ADMITTED")
    if region_mapping.source_dataset_id != mapping_source_manifest.dataset_id:
        raise ValueError("region mapping source dataset does not match its admitted manifest")
    if region_mapping.source_content_sha256 != mapping_source_manifest.content_sha256:
        raise ValueError("region mapping source digest does not match its admitted manifest")
    if region_mapping.source_group_field != "ParentID":
        raise ValueError("WPP age5 region mapping must use ParentID")
    if mapping_source_manifest.provider != age5_manifest.provider:
        raise ValueError("WPP mapping and age5 sources must share the same provider")
    if mapping_source_manifest.release_date != age5_manifest.release_date:
        raise ValueError("WPP mapping and age5 sources must share the same release date")


@dataclass(frozen=True, slots=True)
class CohortPopulationCut:
    year: int
    observation_class: ObservationClass
    validation_eligible: bool
    region_set_version: str
    cohort_set_version: str
    values: Mapping[str, Mapping[AgeCohort, float]]
    lineage: tuple[ObservationLineage, ...]

    @property
    def total_population(self) -> float:
        return sum(
            value for region_values in self.values.values() for value in region_values.values()
        )

    def region_total(self, region_id: str) -> float:
        return sum(self.values[region_id].values())


@dataclass(frozen=True, slots=True)
class CohortPopulationReconciliation:
    year: int
    region_differences: Mapping[str, float]
    global_difference: float
    max_abs_region_difference: float


def reconcile_macroregion_cohort_population(
    cut: CohortPopulationCut,
    *,
    region_ids: tuple[str, ...],
    expected_region_totals: Mapping[str, float],
) -> CohortPopulationReconciliation:
    """Compare cohort sums with an independently governed regional-total cut."""

    if tuple(cut.values) != region_ids:
        raise ValueError("cohort cut region order must exactly match frozen region set")
    if set(expected_region_totals) != set(region_ids):
        raise ValueError("reconciliation totals must exactly cover frozen regions")

    differences: dict[str, float] = {}
    for region_id in region_ids:
        actual = float(cut.region_total(region_id))
        if not math.isfinite(actual) or actual < 0:
            raise ValueError("cohort totals must be finite and nonnegative")
        expected = float(expected_region_totals[region_id])
        if not math.isfinite(expected) or expected < 0:
            raise ValueError("reconciliation totals must be finite and nonnegative")
        differences[region_id] = actual - expected

    frozen_differences = MappingProxyType(differences)
    return CohortPopulationReconciliation(
        year=cut.year,
        region_differences=frozen_differences,
        global_difference=sum(differences.values()),
        max_abs_region_difference=max(abs(value) for value in differences.values()),
    )


def _extract_macroregion_cohort_population(
    reader: csv.DictReader,
    *,
    year: int,
    dataset_id: str,
    content_sha256: str,
    region_mapping: RegionMappingManifest,
    region_set: RegionSet,
    cohort_manifest: AgeCohortManifest,
) -> CohortPopulationCut:
    observation_class = classify_wpp2024_year(year)
    source_to_region = region_mapping.source_to_target
    age_to_cohort = cohort_manifest.source_group_to_cohort
    if set(source_to_region.values()) - set(region_set.ids):
        raise ValueError("region mapping references undeclared target region")

    totals: dict[str, dict[AgeCohort, float]] = {
        region_id: {cohort: 0.0 for cohort in AgeCohort} for region_id in region_set.ids
    }
    country_age_groups: defaultdict[str, set[str]] = defaultdict(set)
    country_parent_ids: dict[str, str] = {}
    seen_parent_groups: set[str] = set()
    seen_age_groups: set[str] = set()
    selected_rows = 0

    for row in reader:
        if row["Time"] != str(year) or not row["ISO3_code"]:
            continue
        if row["Variant"] != WPP2024_AGE5_VARIANT:
            raise ValueError("unexpected WPP age5 variant")
        parent_id = row["ParentID"]
        if parent_id not in source_to_region:
            raise ValueError(f"unmapped WPP parent group: {parent_id}")
        age_group = row["AgeGrp"]
        if age_group not in age_to_cohort:
            raise ValueError(f"unmapped WPP age group: {age_group}")
        iso3_code = row["ISO3_code"]
        previous_parent = country_parent_ids.setdefault(iso3_code, parent_id)
        if previous_parent != parent_id:
            raise ValueError(f"inconsistent WPP parent group for {iso3_code}")
        if age_group in country_age_groups[iso3_code]:
            raise ValueError(f"duplicate WPP age group for {iso3_code}: {age_group}")
        raw_value = row["PopTotal"]
        if not raw_value:
            raise ValueError(f"missing PopTotal for {iso3_code} {year} {age_group}")
        value = float(raw_value) * 1000.0
        if value < 0:
            raise ValueError("WPP age5 population must be nonnegative")
        totals[source_to_region[parent_id]][age_to_cohort[age_group]] += value
        country_age_groups[iso3_code].add(age_group)
        seen_parent_groups.add(parent_id)
        seen_age_groups.add(age_group)
        selected_rows += 1

    if len(country_age_groups) != 237:
        raise ValueError("WPP age5 extraction must contain 237 country/area locations")
    expected_age_groups = set(age_to_cohort)
    expected_age_count = len(expected_age_groups)
    if any(groups != expected_age_groups for groups in country_age_groups.values()):
        raise ValueError("each country/area must contain every frozen age group exactly once")
    if selected_rows != 237 * expected_age_count:
        raise ValueError("unexpected WPP age5 country-row count")
    if seen_parent_groups != set(source_to_region):
        raise ValueError("WPP age5 parent-group coverage is incomplete")
    if seen_age_groups != set(age_to_cohort):
        raise ValueError("WPP age5 age-group coverage is incomplete")

    frozen_values = MappingProxyType(
        {
            region_id: MappingProxyType(dict(region_values))
            for region_id, region_values in totals.items()
        }
    )
    return CohortPopulationCut(
        year=year,
        observation_class=observation_class,
        validation_eligible=(observation_class is ObservationClass.OFFICIAL_ESTIMATE),
        region_set_version=region_set.version,
        cohort_set_version=cohort_manifest.version,
        values=frozen_values,
        lineage=(
            ObservationLineage(
                dataset_id=dataset_id,
                content_sha256=content_sha256,
            ),
        ),
    )


def extract_macroregion_cohort_population(
    path: Path,
    *,
    year: int,
    dataset_id: str,
    content_sha256: str,
    region_mapping: RegionMappingManifest,
    region_set: RegionSet,
    cohort_manifest: AgeCohortManifest,
) -> CohortPopulationCut:
    with _reader(path) as reader:
        return _extract_macroregion_cohort_population(
            reader,
            year=year,
            dataset_id=dataset_id,
            content_sha256=content_sha256,
            region_mapping=region_mapping,
            region_set=region_set,
            cohort_manifest=cohort_manifest,
        )


def extract_macroregion_cohort_population_bytes(
    payload: bytes,
    *,
    year: int,
    dataset_id: str,
    content_sha256: str,
    region_mapping: RegionMappingManifest,
    region_set: RegionSet,
    cohort_manifest: AgeCohortManifest,
) -> CohortPopulationCut:
    """Extract a cohort cut from the exact already-verified gzip payload bytes."""

    with _reader_bytes(payload) as reader:
        return _extract_macroregion_cohort_population(
            reader,
            year=year,
            dataset_id=dataset_id,
            content_sha256=content_sha256,
            region_mapping=region_mapping,
            region_set=region_set,
            cohort_manifest=cohort_manifest,
        )


def render_cohort_population_csv(cut: CohortPopulationCut) -> bytes:
    """Render a cohort cut as deterministic UTF-8 CSV bytes."""

    expected_cohorts = set(AgeCohort)
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=COHORT_POPULATION_CSV_FIELDS,
        lineterminator="\n",
    )
    writer.writeheader()

    for region_id, region_values in cut.values.items():
        if set(region_values) != expected_cohorts:
            raise ValueError("cohort population cut must contain every frozen cohort")
        for cohort in AgeCohort:
            value = float(region_values[cohort])
            rounded = round(value)
            if value < 0:
                raise ValueError("cohort population must be nonnegative")
            if abs(value - rounded) > 0.001:
                raise ValueError("cohort population must resolve to whole persons")
            writer.writerow(
                {
                    "region_id": region_id,
                    "year": cut.year,
                    "cohort_id": cohort.value,
                    "population_persons": int(rounded),
                    "source_observation_class": cut.observation_class.value,
                    "observation_class": ObservationClass.DERIVED.value,
                    "validation_eligible": str(cut.validation_eligible).lower(),
                }
            )

    return buffer.getvalue().encode("utf-8")
