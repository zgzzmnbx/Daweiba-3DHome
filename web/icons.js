const paths = {
  top: '<path d="M4 12h16v8H4zM12 3v6m-3-3 3 3 3-3"/>',
  wall: '<path d="M5 20V8l14-4v12zm0-7 14-4m-7 9V6"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  ruler: '<path d="m3 15 12-12 6 6L9 21zM7 12l2 2m1-5 3 3m0-6 2 2"/>',
  signal: '<path d="M2 13h4l3-8 5 14 3-8h5"/>',
  network: '<rect x="9" y="3" width="6" height="5" rx="1"/><path d="M12 8v5m-7 4v-4h14v4"/><rect x="2" y="17" width="6" height="4" rx="1"/><rect x="16" y="17" width="6" height="4" rx="1"/>',
  terminal: '<path d="m4 6 6 6-6 6m9 0h7"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  cloud: '<path d="M6 18a4.5 4.5 0 0 1-.5-9 6.5 6.5 0 0 1 12.3-.9A5 5 0 0 1 18 18Z"/>',
  rain: '<path d="M5.5 14a3.8 3.8 0 0 1-.4-7.5 5.5 5.5 0 0 1 10.5-.8A4.2 4.2 0 0 1 18 14M8 16l-1.2 3m6.2-2-1.4 3.5M18 16l-1.2 3"/>',
  snow: '<path d="M12 2v20M3.4 7l17.2 10M3.4 17 20.6 7M9.5 4.8 12 7l2.5-2.2M9.5 19.2 12 17l2.5 2.2M4.4 10l3.2-.6-.9-3M17.3 17.6l-.9-3 3.2-.6M4.4 14l3.2.6-.9 3M17.3 6.4l-.9 3 3.2.6"/>',
  syncSky: '<path d="M4 9a8 8 0 0 1 14-3l2 3m0-5v5h-5M20 15a8 8 0 0 1-14 3l-2-3m0 5v-5h5"/>',
  cube: '<path d="m12 3 8.5 4.7v8.6L12 21l-8.5-4.7V7.7zM3.7 7.8l8.3 4.6 8.3-4.6M12 12.4v8.3"/>',
  grid: '<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
  plan: '<path d="M3.5 3.5h17v17h-17zM12 3.5V11H7m5 3v6.5m0-8h8"/>',
  drawing: '<path d="M7 3h9l3 3v15H5V3h2zm8 0v5h4M8 12h8m-8 3h4m-4 3h6"/>',
  chevron: '<path d="m8 10 4 4 4-4"/>',
  right: '<path d="m9 6 6 6-6 6"/>',
  sliders:
    '<path d="M4 7h7m5 0h4M4 17h3m5 0h8"/><circle cx="13.5" cy="7" r="2.5"/><circle cx="9.5" cy="17" r="2.5"/>',
  refresh:
    '<path d="M19.5 9A8 8 0 0 0 5 7.8L3.8 11m.2-5v5h5m-4.5 4a8 8 0 0 0 14.5 1.2l1.2-3.2m-.2 5v-5h-5"/>',
  orbit:
    '<ellipse cx="12" cy="12" rx="10" ry="4.8" transform="rotate(-28 12 12)"/><circle cx="12" cy="12" r="2"/>',
  tag: '<path d="M4 4h7.5L21 13.5 13.5 21 4 11.5z"/><circle cx="8" cy="8" r="1"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5zm-8 9 8 4.5 8-4.5m-16 4 8 4.5 8-4.5"/>',
  minus: '<path d="M5 12h14"/>',
  plus: '<path d="M5 12h14m-7-7v14"/>',
  frame: '<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/><circle cx="12" cy="12" r="3"/>',
  expand: '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',
  collapse: '<path d="M3 8h5V3m13 5h-5V3M8 21v-5H3m13 5v-5h5"/>',
  fullscreen:
    '<path d="M3 8V3h5M21 8V3h-5M3 16v5h5M21 16v5h-5M9 9 3.5 3.5M15 9l5.5-5.5M9 15l-5.5 5.5M15 15l5.5 5.5"/>',
  fullscreenExit:
    '<path d="M8 3v5H3M16 3v5h5M8 21v-5H3M16 21v-5h5M3.5 3.5 8 8M20.5 3.5 16 8M3.5 20.5 8 16M20.5 20.5 16 16"/>',
  sofa: '<path d="M5.5 12V8.5a3 3 0 0 1 3-3h7a3 3 0 0 1 3 3V12M4 11a2 2 0 0 1 2 2v1h12v-1a2 2 0 1 1 4 0v4a1.5 1.5 0 0 1-1.5 1.5h-17A1.5 1.5 0 0 1 2 17v-4a2 2 0 0 1 2-2zm1 7.5V21m14-2.5V21"/>',
  dining: '<path d="M5 3v6m3-6v6M3 3v5a3 3 0 0 0 6 0V3m-3 8v10m12 0V3c-3 2-4 6-4 11h4"/>',
  door: '<path d="M4 21h16M6 21V4h12v17M9 6l6-1v15l-6-2z"/>',
  kitchen: '<path d="M4 7h16v13H4zM4 11h16m-12 3h8v3H8zM7 4h3m4 0h3"/>',
  bath: '<path d="M3 12h18l-2 6H5zM6 12V6a2.5 2.5 0 0 1 5 0m-5 12-1 3m13-3 1 3"/>',
  book: '<path d="M3 4h5a5 5 0 0 1 4 2 5 5 0 0 1 4-2h5v14h-5a5 5 0 0 0-4 2 5 5 0 0 0-4-2H3zm9 2v14"/>',
  bed: '<path d="M3 20v-7l2-6h14l2 6v7M3 16h18M3 13h18M7 10h3m4 0h3"/>',
  sprout: '<path d="M12 21v-7M4 5c6 0 9 3 8 9-5 1-8-3-8-9zm8 8c0-5 4-8 9-8 0 5-4 9-9 8z"/>',
  light: '<path d="M8.2 15.5a6.4 6.4 0 1 1 7.6 0c-1 .8-1.1 1.6-1.2 2.5H9.4c-.1-.9-.2-1.7-1.2-2.5zM10 21h4"/>',
  cover: '<path d="M3 4h18M5 5v15h3l2-7-3-8m12 0v15h-3l-2-7 3-8M5 12h4m6 0h4"/>',
  climate:
    '<rect x="2.8" y="4" width="18.4" height="11" rx="2.2"/><path d="M5.5 11h13m-12 8 1-2m4 4 1-4m4 3 .8-3M17 7h1"/>',
  switch: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 8v3m6-3v3m-4 5h2"/>',
  camera:
    '<rect x="3" y="6" width="13" height="12" rx="2.2"/><path d="m16 10 5-3v10l-5-3z"/><circle cx="9.5" cy="12" r="2.2"/>',
  speaker:
    '<rect x="6" y="3" width="12" height="18" rx="3"/><circle cx="12" cy="8" r="1.4"/><circle cx="12" cy="14.5" r="3"/>',
  router:
    '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 13V6m5 7V4m5 9V6M7 16.5h2m3 0h2m3 0h1"/>',
  humidifier:
    '<path d="M12 3.5C9.4 7.3 6.5 10.6 6.5 14a5.5 5.5 0 0 0 11 0c0-3.4-2.9-6.7-5.5-10.5z"/><path d="M9.5 14.5a2.5 2.5 0 0 0 2.5 2.5"/>',
  sensor: '<path d="M9 14.8V5a3 3 0 0 1 6 0v9.8a5 5 0 1 1-6 0zM12 7v10"/><circle cx="12" cy="18" r="1"/>',
  home: '<path d="m2.5 11 9.5-8 9.5 8M5 10v10h5v-6h4v6h5V10"/>',
  out: '<path d="M12 4H4v16h8m2-12 4 4-4 4m-6-4h12"/>',
  film: '<rect x="3" y="5" width="18" height="15" rx="2"/><path d="M3 10h18M7 5l3 5m3-5 3 5"/><path d="m10 13 4 2-4 2z"/>',
  moon: '<path d="M20.5 14.4A8.5 8.5 0 0 1 9 3a8.8 8.8 0 1 0 11.5 11.4z"/><path d="m17 3 .6 1.9L19.5 5.5l-1.9.6L17 8l-.6-1.9-1.9-.6 1.9-.6z"/>',
  play: '<path d="m9 6 9 6-9 6z"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  search: '<circle cx="10.3" cy="10.3" r="6.2"/><path d="m15 15 5 5"/>',
  pin: '<path d="M19 10c0 5-7 11-7 11S5 15 5 10a7 7 0 0 1 14 0z"/><circle cx="12" cy="10" r="2"/>',
  plug: '<path d="M8 3v5m8-5v5M6 8h12v3a6 6 0 0 1-12 0zm6 9v5"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
  car: '<path d="M5 11.5 7.2 6.8A2 2 0 0 1 9 5.6h6a2 2 0 0 1 1.8 1.2l2.2 4.7"/><path d="M3.5 11.5h17a1.5 1.5 0 0 1 1.5 1.5v3.2a1.3 1.3 0 0 1-1.3 1.3h-1.2v1.2a.8.8 0 0 1-.8.8h-1.4a.8.8 0 0 1-.8-.8v-1.2H7.5v1.2a.8.8 0 0 1-.8.8H5.3a.8.8 0 0 1-.8-.8v-1.2H3.3A1.3 1.3 0 0 1 2 16.2V13a1.5 1.5 0 0 1 1.5-1.5Z"/><circle cx="7" cy="14.5" r="1"/><circle cx="17" cy="14.5" r="1"/>',
  bolt: '<path d="M13 2 5.5 13H12l-1 9 7.5-11H12l1-9Z"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  settings:
    '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
};
export function icon(name) {
  return (
    '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">' +
    (paths[name] || '') +
    '</svg>'
  );
}
export function hydrateIcons(root = document) {
  for (const el of root.querySelectorAll('i[data-icon]')) el.innerHTML = icon(el.dataset.icon);
}
