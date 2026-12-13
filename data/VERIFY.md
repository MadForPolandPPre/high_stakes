# Trip data checklist

Every trip in `trips.json` is a **draft** written by an AI, so all of them start with `"verified": false`.
The numbers are plausible guesses, not facts. Until a person checks a trip, High Stakes shows it with
an "unverified" warning and never gives it more than a **caution** verdict.

## How to verify a trip
1. Find the route on **Waymarked Trails** (hiking map built on OpenStreetMap) or on the local **CAI section** website.
   Wikiloc or Komoot tracks are fine as a cross-check.
2. Check and correct these fields:
   - `lat`, `lon`: the **trailhead** (hikes) or town centre (city trips)
   - `distance_km`, `ascent_m`, `max_elevation_m`
   - `difficulty`: the CAI grade (T, E, EE, EEA); for city trips "easy" or "moderate"
   - `exposed_or_steep`: true if any section turns dangerous with snow, ice or strong wind
   - `travel_from_rome_min`: car time (Google Maps) and public transport time (Moovit or Trenitalia/Cotral).
     Use `null` for public transport if it isn't practical.
   - `public_transport_note`, `water_on_route`, `best_months`
   - city trips: `outdoor_share`, `visit_hours`, opening days
3. Optionally add official pages to `links` (park, CAI section, museum).
4. Set `"verified": true` and write what you checked in `verify_notes`, e.g. "Checked on Waymarked Trails + CAI Tivoli, 13/12".
5. If you changed `lat`, `lon` or `max_elevation_m`, run `python scripts/make_synthetic_fixtures.py`
   (the demo weather files are named after those values).
6. Run `python -m pytest -q` to be sure everything still works.

## Do these first (they're in the demo)
- [x] `tivoli-monte-catillo`: Monte Catillo loop from Tivoli
- [x] `terminillo-summit`: Monte Terminillo summit (check the winter vs summer grade)
- [x] `rieti-monte-navegna`
- [ ] `navegna-vallecupola`: new short route; distance from Riccardo, confirm the climb and start point
- [ ] `lucretili-monte-gennaro`: Monte Gennaro
- [ ] `tivoli-villas`: Villa d'Este and Villa Adriana
- [ ] `anagni`: rainy-day city option (mostly indoors)
- [ ] `ostia-antica`: sunny-day city option (mostly outdoors)

## Everything else
- [ ] `lucretili-monte-pellecchia`
- [ ] `soratte-sant-oreste`
- [ ] `castelli-lago-albano-rim`
- [ ] `castelli-monte-cavo`
- [ ] `castelli-lago-di-nemi`
- [ ] `treja-monte-gelato`
- [ ] `lepini-monte-semprevisa`
- [ ] `simbruini-monte-autore`
- [ ] `sabina-gole-del-farfa`
- [ ] `roma-acquedotti-appia`
- [ ] `martignano-lake-loop`
- [ ] `orvieto`
- [ ] `civita-di-bagnoregio`
- [ ] `castelli-romani-towns`
- [ ] `viterbo`
- [ ] `bracciano`
- [ ] `subiaco`
- [ ] `calcata`

## Places (`places.json`)
Town and area coordinates are approximate centres, used only to search "near" a place.
They're good enough for a 20 km search radius; Nominatim replaces this file's role in phase 4.
