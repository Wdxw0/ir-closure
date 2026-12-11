IRAN SCHOOL CLOSURES MAP
========================
Folder contents
  index.html        the page (double-click to open; needs map_data.js + statuses.js next to it)
  update_status.py  fetches Telegram posts, filters, extracts, merges -> statuses.js / statuses.json
  train_model.py    trains the yes/no classifier from my_headlines.csv -> model.joblib
  extract.py        province / date / grade-level / closed-or-open logic (the important part)
  classifier.py, provinces.py, build_map.py, map_data.js, iran_provinces.geojson
  counties.py, counties_data.js, gazetteer.py   county borders + ~1,500 city/county names (generated; Ministry of Interior list)
  sources.json      which channels / feeds to read
  match_counties.py, build_counties.py   only needed if you rebuild the map data (build_map.py is no longer used)
  sample_posts.py, test_extract.py   real posts from 6 Dec + checks (python test_extract.py)

One-time setup (Windows, in this folder)
  py -m pip install requests beautifulsoup4 scikit-learn joblib numpy
  copy your my_headlines.csv into this folder
  py train_model.py                 -> model.joblib

Every time
  py update_status.py               one update   (or: py update_status.py --loop 10)
  then open index.html (refresh the page)

Try it without internet:  py update_status.py --demo
(statuses.js currently in this folder is that demo, built from 6 Dec posts)

More sources: edit sources.json
    "telegram": ["Akhbare_madrs", "AnotherChannel"]      (public channel names, no @)
    "rss": ["https://some-news-site.ir/rss"]             (RSS/Atom feed address of a news site)
  then run   py update_status.py --check   to see, per source, how many posts it gave and how many had closure info.
  When two or more sources agree about a province, the card says "2 sources".

Keeping it accurate
  - Retrain (label new posts with label_helper.py, then train_model.py) every few days.
  - The first real-world check is tomorrow's posts: compare the map to the official roundup.
  - Closed and online-only are both shown as closed. Primary-only and some-cities-only are "partly closed".
Click a province on the map to zoom in and see its counties (shahrestan). Esc or the back button zooms out.
Map borders: geoBoundaries (CC BY 4.0).
