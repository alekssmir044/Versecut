"""Build the vocal index from the reviewed 1900–1922 National Jukebox dataset.

Source and rights: https://data.labs.loc.gov/jukebox/
Pass a directory with metadata.jsonl and manifest.json. This tool reads no audio.
"""
import hashlib
import json
from pathlib import Path
import re
import sys

HASHES = {
    "manifest.json": "5475b332b3208e2447b65ce672a8fedecde30366185457645e03123c68d4a813",
    "metadata.jsonl": "b20d4e92b1f45f310d758074969ae7c19b28d3fdf7f2ffbd7700316b408a1a62",
}


def build(directory):
    for name, expected in HASHES.items():
        if hashlib.sha256((directory/name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Проверьте новую редакцию источника {name}.")
    files = {row[1]:row for row in json.loads((directory/"manifest.json").read_bytes())["rows"]}
    index = {}
    with (directory/"metadata.jsonl").open(encoding="utf8") as source:
        for line in source:
            item = json.loads(line)
            if item.get("Audio_type")!="Vocal" or not item.get("Recording_catalog_number"):
                continue
            year = int(item["Date"][:4])
            number = str(item["Recording_take_id"])
            if not 1900 <= year <= 1922 or not number.isdigit():
                continue
            key = f"http://www.loc.gov/item/jukebox-{number}/"
            if item["Id"]!=key or key not in files:
                continue
            filename, _, md5, size, url = files[key]
            if (filename!=f"jukebox-{number}_1.mp3" or url!="data.labs.loc.gov/jukebox/audio/"+filename
                    or not re.fullmatch("[0-9a-f]{32}",md5)):
                continue
            singers = []
            for person in item["Contributors"]:
                if (person.get("Role") or "").split(" -- ")[0] not in ("Vocalist", "Vocal Group"):
                    continue
                name = person["Name"].split(" [")[0]
                if ", " in name:
                    last, first = name.split(", ",1)
                    name = first+" "+last
                if name and name not in singers:
                    singers.append(name)
            if singers:
                index[number]=[item["Title"], year, singers, size, md5]
    return index


if __name__=="__main__":
    rows = build(Path(sys.argv[1]))
    output = Path(__file__).resolve().parents[1]/"public_recordings.json"
    output.write_text("{\n"+",\n".join('  "'+n+'": '+json.dumps(rows[n],ensure_ascii=False)
                                      for n in sorted(rows))+"\n}\n", encoding="utf8")
    print(f"Вокальных записей в каталоге — {len(rows)}")
