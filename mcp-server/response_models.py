from pydantic import BaseModel,Field
from typing import List

class GenreWiseResponse(BaseModel):
    genre: str = Field(..., description="TV genre for which the data is reported (e.g. 'Hindi GEC', 'English Movies').")
    year: int = Field(..., description="Year in YYYY format corresponding to the reported data.")
    week: int = Field(..., description="ISO week number (1–53) representing the time period of the report.")
    target: str = Field(..., description="Target demographic segment (e.g. '15-50 ABC', 'F15+', 'M 15+').")
    region: str = Field(..., description="Geographic region or market (e.g. 'HSM', 'India Urban', 'Karnataka').")
    grp_points: float = Field(..., description="Gross Rating Point — cumulative measure of viewership in the specified time period.")
    impressions_in_mil: float = Field(..., description="Total number of impressions (in millions) delivered for the specified segment.")
    watchtime_bil_min: float = Field(..., description="Total watch time (in billion minutes) in given target region in the given week.")
    share_percentage: float = Field(..., description="Percentage share of this genre among all genres viewed by the target audience in the region.")

class AvailableTRResponse(BaseModel):
    genre: str = Field(..., description="TV genre for which the data is reported (e.g. 'Hindi GEC', 'English Movies').")
    available_targets: List[str] = Field(..., description=(
            "List of available target audience segments for the given genre, year, and week. "
            "Each target in this list is part of a valid (target, region) combination available for reporting." ) )
    available_regions: List[str] = Field( ..., description=(
            "List of available regions for the given genre, year, and week. "
            "Each region in this list is part of a valid (target, region) combination available for reporting." ) )

class AvailableGenreResponse(BaseModel):
    available_genres: List[str] = Field( ..., description= "List of available genres in the datalake. List of valid genres available for reporting.")
