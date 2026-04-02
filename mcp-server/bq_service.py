from google.cloud import bigquery
from google.oauth2 import service_account
from fastapi import HTTPException
from request_models import GenreWiseRequest, AvailableTRRequest, AvailableGenreRequest
from response_models import GenreWiseResponse, AvailableTRResponse, AvailableGenreResponse
from settings import GOOGLE_APPLICATION_CREDENTIALS, BQ_PROJECT
from config import SP_GENRE_VIEWERSHIP, SP_AVAILABLE_GENRES, SP_AVAILABLE_TARGET_REGIONS

credentials = service_account.Credentials.from_service_account_file(GOOGLE_APPLICATION_CREDENTIALS)
bq_client = bigquery.Client(credentials=credentials, project=BQ_PROJECT)
# bq_client = bigquery.Client()


def get_viewership_data(req: GenreWiseRequest) -> GenreWiseResponse:
    genre = req.genre.strip().lower()
    target = req.target.strip()
    region = req.region.strip()
    year = req.year
    week = req.week
    ct = req.channel_types or ["FTA", "Paid"]
    rt = req.resolution_types or ["SD", "HD"]

    ct_sql = "[" + ", ".join(f"'{x}'" for x in ct) + "]"
    rt_sql = "[" + ", ".join(f"'{x}'" for x in rt) + "]"

    sql = f"""
    CALL `{SP_GENRE_VIEWERSHIP}`(
      '{genre}', {year}, {week}, '{target}', '{region}', {ct_sql}, {rt_sql}
    );
    """

    try:
        result = list(bq_client.query(sql).result())
        if not result:
            raise HTTPException(404, detail="No data returned.")
        row = result[0]
        return GenreWiseResponse(
            genre=genre,
            year=row["year"],
            week=row["week"],
            target=row["target"],
            region=row["region"],
            grp_points=row["GRP"],
            impressions_in_mil=row["Impressions"],
            watchtime_bil_min=row["watchtime"],
            share_percentage=row["share_percentage"]
        )
    except Exception as e:
        raise HTTPException(500, detail=f"Error running stored procedure: {e}")


def get_available_genres() -> AvailableGenreResponse:
    proc = f"""CALL `{SP_AVAILABLE_GENRES}`()"""

    try:
        query_job = bq_client.query(proc)
        result = query_job.result()

        genre_set = set()
        for row in result:
            genre_set.add(row["genre"])

        if not genre_set:
            raise HTTPException(status_code=404, detail="No genres found.")

        return AvailableGenreResponse(available_genres=list(genre_set))

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error calling stored procedure: {e}")


def get_available_target_regions(req: AvailableTRRequest)-> AvailableTRResponse:
    genre = req.genre.strip().lower()

    proc = f"""CALL `{SP_AVAILABLE_TARGET_REGIONS}`(
      '{genre}'
    ); """

    try:
        query_job = bq_client.query(proc)
        result = query_job.result()

        set_region = set()
        set_target = set()
        for row in result:
            # Each row has region, target
            set_region.add( row["region"])
            set_target.add( row["target"])

        if not set_region:
            raise HTTPException(status_code=404, detail="No region-target combinations found.")

        return AvailableTRResponse(
            genre=genre,
            available_targets=list(set_target),
            available_regions=list(set_region)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error calling stored procedure: {e}")


