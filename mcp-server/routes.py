from fastapi import APIRouter, HTTPException, Body
from request_models import GenreWiseRequest, AvailableTRRequest, AvailableGenreRequest
from response_models import (GenreWiseResponse, AvailableTRResponse, AvailableGenreResponse)
from bq_service import get_viewership_data, get_available_target_regions, get_available_genres

router = APIRouter()

@router.post(
    "/get_tv_viewership_genre_wise",
    operation_id="get_tv_viewership_genre_wise_post",
    summary="Get TV Viewership KPI value for a genre, year, and week",
    description="""
Fetches TV viewership KPIs like GRP, Impressions, watchtime, share_percentage etc.

### Required Fields:
- genre (e.g. "Hindi GEC")

### Optional Fields:
- year (e.g. 2023, 2024, 2025)
- week (e.g. 30,35)
- target: (e.g., "15-50 ABC")
- region: (e.g., "HSM", "HSM Urban")
- channel_types: ["FTA", "Paid"]
- resolution_types: ["SD", "HD"]

If no data is returned, use `/get_available_genre` to fetch valid genres.
""",
    response_model=GenreWiseResponse
)
async def get_tv_viewership_genre_wise(
    data: GenreWiseRequest = Body(
        ...,
        example={
            "genre": "Hindi GEC",
            "year": 2025,
            "week": 33,
            "target": "15-50 ABC",
            "region": "HSM",
            "channel_types": ["FTA", "Paid"],
            "resolution_types": ["HD"]
        }
    )
):
    return get_viewership_data(data)


@router.post(
    "/get_available_target_region",
    operation_id="get_available_target_region_post",
    summary="Get available target regions for a genre",
    description=(
        """
        Returns the list of available **regions** and **target demographics** for a given genre.
        This endpoint helps:
        - Determine valid region-target combinations for a genre
        - Build UI dropdowns dynamically
        - Validate input before calling `/get_tv_viewership_genre_wise`
        ### 📥 Example Request (JSON):
        {
          "genre": "Hindi GEC"
        }
        ### 🧪 Example curl Call:
        curl -X POST http://<hosturl>/get_available_target_region 
             -H Content-Type: application/json 
             -d '{
           "genre": "Hindi GEC"
         }'
        ### 📤 Example Response:
        {
          "genre": "hindi gec",
          "available_targets": ["
            "15-50 ABC",
            "M 15+ AB",
            "F 15+ AB"
          ],
          "available_regions": [
            "HSM",
            "HSM Urban",
            "HSM Rural"
          ]
        }
        
- If no data is returned, use `/get_available_genre` to fetch valid genres.
        """
    ),
    response_model=AvailableTRResponse
)
async def get_available_target_region(
    data: AvailableTRRequest = Body(
        ...,
        example={
            "genre": "Hindi GEC"
        }
    )
):
    return get_available_target_regions(data)


@router.post(
    "/get_available_genre",
    operation_id="get_available_genres_post",
    summary="Get available genre values",
    description="""
Returns a list of valid genres that can be used in the TV viewership query.

Use this endpoint:
- To show available genre options to the user
- To show valid genre values to the user
- When `/get_tv_viewership_genre_wise_post` returns an error like "No data returned"

### Example Call:
```bash
curl -X POST http://<hosturl>/get_available_genre
""",
    response_model=AvailableGenreResponse
)
async def get_available_genre():
    return get_available_genres()


