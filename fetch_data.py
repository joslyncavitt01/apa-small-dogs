"""Pulls currently adoptable small dogs from ShelterLuv (BigQuery) into data/dogs.json.

Rules:
- Dog, not deleted from ShelterLuv, status starts with 'Available' (stray holds excluded).
- sizeGroup 'Small (0-24)'.
- Adults (12+ months) must weigh 24 lb or less.
- Puppies only if the breed is a small breed, since lab/shepherd/pit puppies are
  'Small' today only because of current weight.
"""
import json, re
from datetime import datetime
from zoneinfo import ZoneInfo
from google.cloud import bigquery

SQL = """
WITH d AS (
  SELECT animalInternalID, animalAID, TRIM(name) name, breed, sex, animalDoB,
         DATE_DIFF(CURRENT_DATE('America/Chicago'), animalDoB, MONTH) age_mo,
         currentWeightPounds lbs, status, websiteMemo, color, altered,
         COALESCE(lastIntakeDate, arrivalDate) intake,
         COALESCE(currentLocationTier1, '') loc1, COALESCE(currentLocationTier2, '') loc2
  FROM `apa-data-410213.shelterluv.Animals`
  WHERE species = 'Dog' AND deletedFromSL = false
    AND sizeGroup LIKE 'Small%'
    AND status LIKE 'Available%' AND status NOT LIKE '%Stray Hold%'
),
p AS (
  SELECT animalInternalID, ARRAY_AGG(photoUrl ORDER BY createdAt DESC) photos
  FROM `apa-data-410213.shelterluv.AnimalPhotos`
  WHERE animalInternalID IN (SELECT animalInternalID FROM d)
  GROUP BY 1
),
v AS (
  SELECT animalInternalID, ARRAY_AGG(COALESCE(youtubeUrl, embedUrl) ORDER BY createdAt DESC) videos
  FROM `apa-data-410213.shelterluv.AnimalVideos`
  WHERE animalInternalID IN (SELECT animalInternalID FROM d)
  GROUP BY 1
),
t AS (
  -- public (website) attributes only; internal behavior/medical flags stay out
  SELECT animalInternalID, ARRAY_AGG(DISTINCT TRIM(attributeName)) traits
  FROM `apa-data-410213.shelterluv.AnimalAttributeHistory`
  WHERE dateEnd IS NULL AND attributePublish
    AND animalInternalID IN (SELECT animalInternalID FROM d)
    AND attributeName NOT LIKE 'DIY Adoption%'
  GROUP BY 1
)
SELECT d.*, p.photos, v.videos, t.traits
FROM d LEFT JOIN p USING (animalInternalID) LEFT JOIN v USING (animalInternalID)
LEFT JOIN t USING (animalInternalID)
"""

SMALL_BREEDS = re.compile(
    r"chihuahua|maltese|poodle, (miniature|toy)|schnauzer, miniature|yorkshire|shih tzu|"
    r"dachshund|pomeranian|pug|griffon|jack russell|rat terrier|terrier, rat|papillon|"
    r"pekingese|havanese|bichon|lhasa|cavalier|west highland|cairn|pinscher, miniature|"
    r"miniature pinscher|boston terrier|french bulldog|italian greyhound|maltipoo|"
    r"mixed breed \(small\)|toy fox|japanese chin|coton|silky|norfolk|norwich|border terrier",
    re.I)

LARGE_BREEDS = re.compile(
    r"retriever|labrador|shepherd|pit bull|boxer|husky|mastiff|great dane|rottweiler|"
    r"doberman|pyrenees|hound|collie|heeler|cattle dog|catahoula|bulldog, american|pointer|"
    r"mixed breed \((medium|large)\)", re.I)

PLACEHOLDER = re.compile(r"new to (Austin|APA)", re.I)
GENERIC = "New to Austin Pets Alive! and ready to meet the family who will take them home."


def campus(l1, l2, status):
    if "Foster" in status:
        return "In a foster home"
    both = f"{l1} {l2}".lower()
    if "elgin" in both or "th (" in both or "transport hub" in both:
        return "Transport Hub, Elgin"
    if "tarrytown" in both:
        return "Tarrytown Adoption Center"
    if "tlac" in both or "building" in both:
        return "Town Lake Animal Center"
    return "At the shelter"


def age_label(mo):
    if mo is None:
        return ""
    if mo < 12:
        return f"{max(mo,1)} month{'s' if mo != 1 else ''}"
    return f"{mo // 12} year{'s' if mo >= 24 else ''}"


def main():
    rows = list(bigquery.Client(project="apa-data-410213").query(SQL).result())
    dogs = []
    for r in rows:
        mo, lbs = r["age_mo"], r["lbs"]
        if r["name"] and re.search(r"_\d", r["name"]):
            continue  # placeholder duplicate records
        if mo is not None and mo >= 12:
            if lbs is not None and lbs > 24:
                continue
        elif not SMALL_BREEDS.search(r["breed"] or "") or LARGE_BREEDS.search(r["breed"] or ""):
            continue
        if not r["photos"]:
            continue
        memo = (r["websiteMemo"] or "").strip()
        bio = GENERIC if (not memo or PLACEHOLDER.search(memo)) else memo
        dogs.append({
            "id": r["animalAID"], "name": r["name"], "breed": r["breed"], "sex": r["sex"],
            "ageMonths": mo, "age": age_label(mo),
            "weight": f"{round(lbs)} lb" if lbs else "",
            "where": "In a foster home" if "Foster" in r["status"] else "At the shelter",
            "photo": r["photos"][0], "photos": list(r["photos"])[:12],
            "videos": [x for x in (r["videos"] or []) if x][:3],
            "traits": sorted(r["traits"] or []),
            "color": (r["color"] or "").strip(),
            "altered": bool(r["altered"]),
            "since": r["intake"].strftime("%B %Y") if r["intake"] else "",
            "daysWithUs": (datetime.now(ZoneInfo("America/Chicago")).date() - r["intake"]).days if r["intake"] else None,
            "campus": campus(r["loc1"], r["loc2"], r["status"]),
            "stage": "Puppy" if (mo or 0) < 12 else ("Senior" if mo >= 96 else "Adult"),
            "bio": bio,
        })
    dogs.sort(key=lambda d: (d["ageMonths"] is None, d["ageMonths"] or 0))
    out = {"updated": datetime.now(ZoneInfo("America/Chicago")).strftime("%B %-d, %Y at %-I:%M %p"),
           "dogs": dogs}
    with open("data/dogs.json", "w") as f:
        json.dump(out, f, indent=1)
    print(f"{len(dogs)} dogs written")


if __name__ == "__main__":
    main()
