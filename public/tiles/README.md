# Offline Tiles & PMTiles for Chennai (Adyar–Velachery Corridor)

ResQ-Sight bundles `chennai_corridor_offline.geojson` in this folder so the **Offline Vector** basemap renders road corridors, canal hydrology, and sector bounds with zero internet connectivity.

## Generating a Full Raster/Vector `chennai.pmtiles` Archive

To package full OpenStreetMap streets/buildings for offline field tablets covering Tamil Nadu (`76.2,8.05,80.45,13.65`) or the Chennai flood corridor (`80.15,12.95,80.32,13.12`):

1. Download the Southern India Geofabrik extract (`southern-zone-latest.osm.pbf`).
2. Clip to Chennai / Tamil Nadu with `osmium`:
   ```bash
   osmium extract --bbox=80.15,12.95,80.32,13.12 southern-zone-latest.osm.pbf -o chennai.osm.pbf
   ```
3. Build vector tiles with `planetiler` or `tilemaker` directly to PMTiles:
   ```bash
   tilemaker --input chennai.osm.pbf --output public/tiles/chennai.pmtiles
   ```
   *(Or convert an `.mbtiles` output via `pmtiles convert chennai.mbtiles public/tiles/chennai.pmtiles`.)*
4. Set `VITE_OFFLINE_PMTILES_URL="/tiles/chennai.pmtiles"` in `.env`.
