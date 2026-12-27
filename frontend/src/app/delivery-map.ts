import { Component, ElementRef, EventEmitter, Input, Output, ViewChild } from '@angular/core';
import type { Map as LeafletMap, CircleMarker } from 'leaflet';

const centres: Record<string, [number, number]> = {
  Bengaluru: [12.9716, 77.5946],
  Mumbai: [19.076, 72.8777],
  Delhi: [28.6139, 77.209],
  Hyderabad: [17.385, 78.4867],
  Chennai: [13.0827, 80.2707],
  Pune: [18.5204, 73.8567],
};

@Component({
  selector: 'delivery-map',
  template: `
    <small
      >Tap the map to set the delivery pin. Zoom in to check the entrance, then save your
      changes.</small
    >
    <div #canvas class="delivery-map" role="region" aria-label="Delivery location map"></div>
    @if (error) {
      <small role="status" class="warn">{{ error }}</small>
    }
  `,
})
export class DeliveryMap {
  @Input() city = '';
  @Input() latitude: number | null = null;
  @Input() longitude: number | null = null;
  @Output() picked = new EventEmitter<{ latitude: number; longitude: number }>();
  @ViewChild('canvas') canvas!: ElementRef<HTMLDivElement>;
  private map?: LeafletMap;
  private pin?: CircleMarker;
  private destroyed = false;
  error = '';
  async ngAfterViewInit() {
    try {
      const L = await import('leaflet');
      if (this.destroyed) return;
      const map = (this.map = L.map(this.canvas.nativeElement, { scrollWheelZoom: false }));
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      })
        .on(
          'tileerror',
          () =>
            (this.error =
              'Map tiles unavailable. Use current location or enter coordinates below.'),
        )
        .addTo(map);
      this.pin = L.circleMarker([0, 0], {
        radius: 10,
        color: '#fff',
        fillColor: '#c34100',
        fillOpacity: 1,
        weight: 3,
        interactive: false,
      });
      map.on('click', ({ latlng }) => {
        const point = latlng.wrap();
        this.picked.emit({ latitude: +point.lat.toFixed(6), longitude: +point.lng.toFixed(6) });
      });
      this.ngOnChanges();
    } catch {
      this.error = 'Could not load the map. You can still enter coordinates below.';
    }
  }
  ngOnChanges() {
    if (!this.map || !this.pin) return;
    const lat = this.latitude,
      lng = this.longitude;
    if (lat == null || lng == null || Math.abs(lat) > 90 || Math.abs(lng) > 180) {
      this.pin.remove();
      this.map.setView(centres[this.city] ?? centres['Bengaluru'], 12);
      return;
    }
    this.map.setView([lat, lng], Math.max(16, this.map.getZoom() || 0));
    this.pin.setLatLng([lat, lng]).addTo(this.map);
  }
  ngOnDestroy() {
    this.destroyed = true;
    this.map?.remove();
  }
}
