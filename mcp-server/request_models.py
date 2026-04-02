from pydantic import BaseModel, Field
from typing import List, Optional

class GenreWiseRequest(BaseModel):
    genre: str = Field(..., description="TV genre (e.g. 'Hindi GEC', 'Hindi Movies', 'Bengali GEC','Bengali Movies','Bengali Music','English GEC','English Movies','English Music','Gujarati GEC','Gujarati Movies','Hindi GEC','Hindi Movies','Hindi Music','Hindi News','Hindi Religious','Infotainment','Kannada GEC','Kannada Movies','Kids','Malayalam GEC','Malayalam Movies','Marathi GEC','Marathi Movies','Oriya GEC','Oriya Movies','Sport','Tamil GEC','Tamil Movies','Telugu GEC','Telugu Movies')")
    year: int = Field(0, description="Year in YYYY format (e.g. 2020, 2025) ")
    week: int = Field(0, description="Week number (e.g. 30, 32, 35) ")
    target: str = Field('', description="""Target consumer segment (e.g. '15+ A', '15+', '15-50 ABC', '2-14', 'F 15+ AB', 'F15+', 'F15+ABC', 'M 15+ AB', 'M 15+', 'M15+ABC', 'MF13+AB', 'MF15+AB', 'MF15+ABC', 'MF22+AB'""" )
    region: str = Field('', description="""Region for consumer segment (e.g. 'HSM Rural', 'HSM Urban', 'HSM', 'India 1MN+', 'India Megacities', 'India Rural', 'India Urban', 'India', 'Karnataka - Rural', 'Karnataka - Urban', 'Karnataka 1MN+', 'Karnataka Megacities', 'Karnataka', 'Kerala - Rural', 'Kerala - Urban', 'Kerala 1MN+', 'Kerala', 'MAH-WB-South Rural', 'MAH-WB-South Urban', 'MAH-WB-South', 'MP/Chhattisgarh - Rural', 'MP/Chhattisgarh - Urban', 'MP/Chhattisgarh 1MN+', 'MP/Chhattisgarh', 'Mah / Goa - Rural', 'Mah / Goa - Urban', 'Mah / Goa 1MN+', 'Mah / Goa Megacities', 'Mah / Goa', 'Odisha - Rural', 'Odisha - Urban', 
    'Odisha', 'Pun / Har / Cha / HP / J&K - Rural', 'Pun / Har / Cha / HP / J&K - Urban', 'Pun / Har / Cha / HP / J&K', 'West Bengal'""")
    channel_types: List[str] = Field(default_factory=lambda: ["FTA", "Paid"], description="List of channel types (e.g. ['FTA'], ['Paid'], ['FTA', 'Paid'])")
    resolution_types: List[str] = Field(default_factory=lambda: ["SD", "HD"], description="List of resolution types (e.g. ['SD'], ['HD'], ['SD', 'HD'])" )


class AvailableTRRequest(BaseModel):
    genre: str = Field(..., description="TV genre for which target-region availability is being reported.")

class AvailableGenreRequest(BaseModel):
    pass
