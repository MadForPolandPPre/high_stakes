# Trip data checklist

Every trip in `trips.json` has a `check_status`, shown to the user next to the verdict:

| `check_status` | Meaning | Best possible verdict |
|---|---|---|
| `verified` (`"verified": true`) | Walked or checked on the ground by our team or a club | go |
| `source_checked` | Every number checked against the published pages in `sources` (CAI sections, parks, tourist boards, Komoot, Wikiloc...); not walked by us | go, with a reason saying so |
| `draft` | Written by an AI, not checked | caution |

The 26 original trips around Rome started as drafts (4 are now verified). The 100 Italy-wide hikes were
added as `source_checked`: each has at least one source link, and `verify_notes` says which number came
from which page and which ones are estimates (usually a highest point or a trek's daily split).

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
- [x] `navegna-vallecupola`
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

## Italy-wide hikes (`source_checked`): walk them to mark them verified
For these, also check the estimates listed in `verify_notes`, the trailhead coordinates, and for treks
each stage's `lat`/`lon` (the day's end point, used for that day's forecast) and `max_elevation_m`.
After changing coordinates or elevations, run `python scripts/make_synthetic_fixtures.py`.
Public transport notes for these trips are general guidance and were not checked against timetables.

### Abruzzo
- [ ] `abr-corno-grande`: Corno Grande (Gran Sasso) normal route from Campo Imperatore
- [ ] `abr-monte-amaro`: Monte Amaro (Majella) from Blockhaus
- [ ] `abr-rocca-calascio`: Rocca Calascio from Santo Stefano di Sessanio
- [ ] `abr-val-di-rose`: Val di Rose and Forca Resuni from Civitella Alfedena
- [ ] `abr-cammino-dei-briganti`: Cammino dei Briganti (7-day loop) (7 days)
- [ ] `abr-lago-di-scanno`: Lago di Scanno: the 'heart' path
- [ ] `abr-eremo-san-bartolomeo`: Eremo di San Bartolomeo in Legio from Roccamorice

### Aosta Valley
- [ ] `vda-rifugio-bonatti`: Rifugio Bonatti loop from Lavachey
- [ ] `vda-rifugio-vittorio-sella`: Rifugio Vittorio Sella from Valnontey
- [ ] `vda-cascate-rutor`: Rutor waterfalls loop from La Joux
- [ ] `vda-rifugio-vittorio-emanuele`: Rifugio Vittorio Emanuele II from Pont
- [ ] `vda-rifugio-elisabetta`: Rifugio Elisabetta from La Visaille

### Apulia
- [ ] `pug-foresta-umbra`: Foresta Umbra loop from Sfilzi

### Basilicata
- [ ] `bas-serra-di-crispo`: Serra di Crispo and the Garden of the Gods
- [ ] `bas-monte-pollino`: Monte Pollino from Colle dell'Impiso
- [ ] `bas-matera-murgia`: Matera: Murgia park path 406 and the Murgia Timone viewpoint
- [ ] `bas-sette-pietre`: Path of the Seven Stones: Castelmezzano and Pietrapertosa

### Calabria
- [ ] `cal-pietra-cappa`: Pietra Cappa in the Valley of the Great Stones
- [ ] `cal-cascata-marmarico`: Cascata del Marmarico from Bivongi
- [ ] `cal-cascate-maesano`: Cascate del Maesano (Amendolea falls)

### Campania
- [ ] `cam-sentiero-degli-dei`: Sentiero degli Dei (Path of the Gods): Bomerano to Positano
- [ ] `cam-vesuvio-gran-cono`: Vesuvius crater rim: path 5 'Il Gran Cono'
- [ ] `cam-valle-delle-ferriere`: Valle delle Ferriere from Amalfi
- [ ] `cam-punta-campanella`: Punta Campanella loop from Termini
- [ ] `cam-capri-sentiero-dei-fortini`: Capri: Sentiero dei Fortini
- [ ] `cam-sentiero-dei-limoni`: Sentiero dei Limoni: Maiori to Minori

### Emilia-Romagna
- [ ] `emr-via-degli-dei`: Via degli Dei, Bologna to Florence (6 days) (6 days)
- [ ] `emr-corno-alle-scale`: Corno alle Scale and Lago Scaffaiolo from Cavone
- [ ] `emr-pietra-di-bismantova`: Pietra di Bismantova (CAI 697)

### Friuli-Venezia Giulia
- [ ] `fvg-laghi-di-fusine`: Laghi di Fusine lake loop
- [ ] `fvg-monte-lussari`: Monte Lussari by the Pilgrim's path

### Lazio
- [ ] `laz-monte-circeo`: Monte Circeo: Uliveto path and Picco di Circe

### Liguria
- [ ] `lig-sentiero-azzurro`: Sentiero Azzurro: Monterosso to Corniglia
- [ ] `lig-portofino-san-fruttuoso`: Portofino to San Fruttuoso via Base 0

### Lombardy
- [ ] `lom-sentiero-del-viandante`: Sentiero del Viandante (4 days, Lake Como) (4 days)
- [ ] `lom-grigna-settentrionale`: Grigna Settentrionale (Grignone) from Cainallo
- [ ] `lom-val-di-mello`: Val di Mello from San Martino to Rasica
- [ ] `lom-greenway-lago-di-como`: Greenway del Lago di Como
- [ ] `lom-monte-isola-ceriola`: Madonna della Ceriola on Monte Isola
- [ ] `lom-rifugio-bignami`: Rifugio Bignami and the Fellaria glacier view

### Marche
- [ ] `mar-lago-di-pilato`: Lago di Pilato from Foce
- [ ] `mar-monte-vettore`: Monte Vettore from Forca di Presta
- [ ] `mar-gola-infernaccio`: Gola dell'Infernaccio and the San Leonardo hermitage
- [ ] `mar-monte-conero`: Monte Conero: Passo del Lupo and the two viewpoints from Sirolo

### Molise
- [ ] `mol-monte-miletto`: Monte Miletto from Campitello Matese

### Piedmont
- [ ] `pie-rocciamelone`: Rocciamelone from La Riposa
- [ ] `pie-sacra-san-michele`: Sacra di San Michele by the Via Crucis
- [ ] `pie-alpe-devero`: Alpe Devero, Lago delle Streghe and Crampiolo loop
- [ ] `pie-pian-del-re-lakes`: Monviso lakes loop from Pian del Re
- [ ] `pie-giro-del-monviso`: Giro del Monviso (3 days, hut to hut) (3 days)
- [ ] `pie-pian-del-valasco`: Pian del Valasco from Terme di Valdieri
- [ ] `pie-col-rosset-nivolet`: Laghi Rosset and Col Rosset from the Colle del Nivolet

### Sardinia
- [ ] `sar-gorropu`: Gola di Gorropu from Genna Silana
- [ ] `sar-cala-goloritze`: Cala Goloritzé from Su Porteddu
- [ ] `sar-tiscali`: Tiscali nuraghic village from the Lanaittu valley
- [ ] `sar-punta-la-marmora`: Punta La Marmora from S'Arena
- [ ] `sar-cala-luna`: Cala Luna from Cala Fuili

### Sicily
- [ ] `sic-etna-valle-del-bove`: Etna: Valle del Bove from the Schiena dell'Asino
- [ ] `sic-etna-monti-sartorius`: Etna: Monti Sartorius nature trail
- [ ] `sic-riserva-zingaro`: Riserva dello Zingaro: mid-slope path and coast path
- [ ] `sic-pizzo-carbonara`: Pizzo Carbonara from Piano Battaglia
- [ ] `sic-cavagrande-cassibile`: Cavagrande del Cassibile: Scala Cruci to the pools
- [ ] `sic-vulcano-gran-cratere`: Vulcano: the Gran Cratere (Aeolian Islands)

### Trentino-Alto Adige
- [ ] `taa-seceda`: Seceda and Rifugio Firenze loop from Col Raiser
- [ ] `taa-lago-di-braies`: Lago di Braies lakeside loop
- [ ] `taa-giro-del-sassolungo`: Sassolungo and Sassopiatto circuit from Passo Sella
- [ ] `taa-adolf-munkel`: Adolf Munkel trail under the Odle
- [ ] `taa-alpe-di-siusi`: Alpe di Siusi: Compatsch, Monte Piz and Saltria
- [ ] `taa-rifugio-puez`: Rifugio Puez from Passo Gardena, down the Vallunga
- [ ] `taa-vajolet-re-alberto`: Vajolet towers and Rifugio Re Alberto from Ciampedie
- [ ] `taa-vallesinella-tuckett`: Vallesinella waterfalls and Rifugio Tuckett
- [ ] `taa-rifugio-rosetta`: Rifugio Rosetta and the Pale plateau from San Martino di Castrozza
- [ ] `taa-sass-de-putia`: Sass de Putia circuit from Passo delle Erbe
- [ ] `taa-picco-di-vallandro`: Picco di Vallandro (Dürrenstein) from Prato Piazza
- [ ] `taa-viel-del-pan`: Viel del Pan from Passo Pordoi
- [ ] `taa-lago-di-tovel`: Lago di Tovel lakeside loop
- [ ] `taa-sentiero-del-ponale`: Sentiero del Ponale from Riva del Garda to Pregasina
- [ ] `taa-piz-boe`: Piz Boè from Sass Pordoi
- [ ] `taa-meraner-hoehenweg`: Meraner Höhenweg / Alta Via di Merano (6-day loop) (6 days)
- [ ] `taa-fanes-plateau`: Fanes plateau: Pederü to Rifugio Fanes and Lago di Limo
- [ ] `taa-lago-di-antermoia`: Lago di Antermoia from Mazzin via Val Udai

### Tuscany
- [ ] `tus-monte-forato`: Monte Forato natural arch from Fornovolasco
- [ ] `tus-pania-della-croce`: Pania della Croce from Piglionico
- [ ] `tus-monte-capanne`: Monte Capanne loop from Marciana (Elba)
- [ ] `tus-maremma-le-torri`: Maremma park: the towers path (A2)
- [ ] `tus-val-d-orcia-pienza`: Val d'Orcia loop from Pienza
- [ ] `tus-monte-falterona`: Monte Falterona and the source of the Arno
- [ ] `tus-monte-amiata`: Monte Amiata summit loop from Rifugio Amiatino

### Umbria
- [ ] `umb-monte-subasio`: Monte Subasio from Assisi via the Eremo delle Carceri
- [ ] `umb-cascata-delle-marmore`: Marmore falls paths
- [ ] `umb-monte-cucco`: Monte Cucco loop from Val di Ranco

### Veneto
- [ ] `ven-tre-cime-di-lavaredo`: Tre Cime di Lavaredo loop from Rifugio Auronzo
- [ ] `ven-lago-di-sorapis`: Lago di Sorapis from Passo Tre Croci
- [ ] `ven-croda-da-lago`: Croda da Lago and Lago Federa loop
- [ ] `ven-lagazuoi`: Rifugio Lagazuoi from Passo Falzarego
- [ ] `dol-alta-via-1-north`: Alta Via 1 Dolomites, northern half (5 days, hut to hut) (5 days)
- [ ] `ven-cinque-torri-nuvolau`: Cinque Torri and Rifugio Nuvolau
- [ ] `ven-monte-baldo-ventrar`: Monte Baldo: Sentiero del Ventrar
- [ ] `ven-monte-piana`: Monte Piana open-air WWI museum from Misurina
- [ ] `ven-monte-ortigara`: Monte Ortigara WWI memorial loop from Piazzale Lozze

## Places (`places.json`)
Town and area coordinates are approximate centres, used to search "near" a place and as start points
for rough car estimates. Anything not listed is looked up on OpenStreetMap (Nominatim).
