// Measurements are traced in metres on the supplied reference, with Z down.
// The apartment has the opposite handedness. Its world-space layout is
// derived below; room and device IDs belong to the household in either view.
const rect = (x, z, right, bottom) => [
  [x, z],
  [right, z],
  [right, bottom],
  [x, bottom],
];
export const calibration = { origin: [115, 95], end: [530, 488], size: [9.4, 8.85] };
const sourceFootprint = [
  [0, 0],
  [4.55, 0],
  [4.55, 1.45],
  [9.4, 1.45],
  [9.4, 7.85],
  [3.6, 7.85],
  [3.6, 8.85],
  [0, 8.85],
];

const sourceRooms = [
  {
    id: 'living',
    name: '客厅',
    icon: 'sofa',
    floor: 'wood',
    label: [1.65, 6.2],
    polygon: rect(0, 4.73, 3.43, 7.68),
  },
  {
    id: 'dining',
    name: '餐厅',
    icon: 'dining',
    floor: 'wood',
    label: [2.06, 3.28],
    polygon: [
      [0, 2.18],
      [3.44, 2.18],
      [3.44, 3.58],
      [7.29, 3.58],
      [7.29, 4.73],
      [0, 4.73],
    ],
  },
  {
    id: 'entry',
    name: '玄关',
    icon: 'door',
    floor: 'tile',
    label: [1.02, 1.32],
    polygon: rect(0, 0, 1.91, 2.18),
  },
  {
    id: 'kitchen',
    name: '厨房',
    icon: 'kitchen',
    floor: 'tile',
    label: [3.18, 1.48],
    polygon: [
      [1.91, 0],
      [4.55, 0],
      [4.55, 2.48],
      [3.44, 2.48],
      [3.44, 2.18],
      [1.91, 2.18],
    ],
  },
  {
    id: 'bath',
    name: '卫生间',
    icon: 'bath',
    floor: 'tile',
    label: [5.26, 2.66],
    polygon: [
      [4.55, 1.45],
      [6.1, 1.45],
      [6.1, 3.58],
      [3.44, 3.58],
      [3.44, 2.48],
      [4.55, 2.48],
    ],
  },
  {
    id: 'study',
    name: '书房',
    icon: 'book',
    floor: 'wood',
    label: [7.69, 2.83],
    polygon: [
      [6.1, 1.45],
      [9.4, 1.45],
      [9.4, 3.99],
      [7.29, 3.99],
      [7.29, 3.58],
      [6.1, 3.58],
    ],
  },
  {
    id: 'master',
    name: '主卧',
    icon: 'bed',
    floor: 'wood',
    label: [7.67, 5.91],
    polygon: [
      [7.29, 3.99],
      [9.4, 3.99],
      [9.4, 7.85],
      [6.1, 7.85],
      [6.1, 4.73],
      [7.29, 4.73],
    ],
  },
  {
    id: 'bedroom',
    name: '次卧',
    icon: 'bed',
    floor: 'wood',
    label: [4.64, 6.23],
    polygon: rect(3.43, 4.73, 6.1, 7.85),
  },
  {
    id: 'balcony',
    name: '阳台',
    icon: 'sprout',
    floor: 'tile',
    label: [1.57, 8.26],
    polygon: [
      [0, 7.68],
      [3.43, 7.68],
      [3.43, 7.85],
      [3.6, 7.85],
      [3.6, 8.85],
      [0, 8.85],
    ],
  },
];

// A wall runs along one axis. Doors specify the hinge end and the signed
// opening direction on the perpendicular axis. Windows are real wall gaps.
const windowGap = (a, b) => ({ a, b, kind: 'window' });
const doorGap = (a, b, hinge, sign) => ({ a, b, kind: 'door', hinge, sign });
const wall = (axis, at, a, b, width, outer, gaps = []) => ({ axis, at, a, b, width, outer, gaps });
const walls = [
  wall('x', 0.1, 0, 4.55, 0.2, true, [doorGap(0.5, 1.6, 'a', 1), windowGap(2.93, 4.14)]),
  wall('z', 0.1, 0.2, 8.85, 0.2, true, [windowGap(3.37, 4.68)]),
  wall('z', 4.45, 0.18, 2.16, 0.2, true),
  wall('x', 1.55, 4.45, 9.4, 0.2, true, [windowGap(5.17, 5.84), windowGap(6.27, 8.72)]),
  wall('z', 9.3, 1.62, 7.85, 0.2, true, [windowGap(3.55, 4.63)]),
  wall('x', 7.75, 3.44, 9.36, 0.2, true, [windowGap(4.44, 5.79), windowGap(7.53, 8.99)]),
  wall('z', 3.5, 7.75, 8.77, 0.2, true),
  wall('x', 8.75, 0, 3.6, 0.2, true, [windowGap(0.67, 3.03)]),
  wall('z', 1.76, 0.17, 0.86, 0.1, false),
  wall('x', 2.13, 3.42, 4.54, 0.18, false),
  wall('x', 2.48, 3.44, 4.55, 0.1, false),
  wall('z', 4.5, 2.13, 2.49, 0.1, false),
  wall('z', 3.44, 2.13, 3.61, 0.1, false),
  wall('x', 3.57, 3.4, 6.13, 0.1, false, [doorGap(4.59, 5.4, 'a', -1)]),
  wall('z', 6.1, 1.63, 3.58, 0.1, false),
  wall('x', 3.57, 6.1, 7.3, 0.1, false, [doorGap(6.25, 7.13, 'a', -1)]),
  wall('z', 7.29, 3.55, 4.73, 0.1, false),
  wall('x', 3.99, 7.29, 9.23, 0.1, false),
  wall('z', 3.47, 4.73, 7.75, 0.1, false),
  wall('x', 4.73, 3.42, 7.32, 0.1, false, [doorGap(5.03, 5.9, 'b', 1), doorGap(6.25, 7.12, 'a', 1)]),
  wall('z', 6.1, 4.73, 7.75, 0.1, false),
];

// Centres and rotations follow the furniture symbols on the plan. The small
// movable items are illustrative and have no effect on room hit testing.
const furniture = [
  ['living', 'rug', 1.9, 6.29, 0, 2.51, 2.74],
  ['living', 'sofa', 2.96, 6.27, -90, 2.25, 0.81],
  ['living', 'lounge', 1.75, 7.32, 180, 0.8, 0.72],
  ['living', 'coffee', 1.8, 6.32, 0, 0.69, 1.05],
  ['living', 'media', 0.38, 6.12, 90, 1.76, 0.31],
  ['living', 'side', 3.06, 5.03, 0, 0.5, 0.46],
  ['living', 'side', 3.06, 7.43, 0, 0.47, 0.41],
  ['dining', 'table', 2.34, 2.91, 0, 0.75, 1.22],
  ...[2.52, 3.2].flatMap((z) => [
    ['dining', 'chair', 1.81, z, 90, 0.43, 0.45],
    ['dining', 'chair', 2.88, z, -90, 0.43, 0.45],
  ]),
  ['entry', 'bench', 0.38, 1.49, 90, 1.56, 0.34],
  ['kitchen', 'counter', 3.01, 0.48, 0, 2.38, 0.56],
  ['kitchen', 'counter', 4.12, 1.35, 90, 1.25, 0.51],
  ['kitchen', 'sink', 3.25, 0.47, 0, 0.69, 0.4],
  ['kitchen', 'hob', 4.11, 1.32, 90, 0.72, 0.42],
  ['kitchen', 'fridge', 2.24, 0.55, 0, 0.7, 0.65],
  ['bath', 'toilet', 5.62, 2.12, 90, 0.46, 0.7],
  ['bath', 'vanity', 5.75, 3.02, 90, 0.79, 0.43],
  ['bath', 'shower', 3.98, 3.01, 0, 0.91, 0.94],
  ['study', 'desk', 7.29, 1.94, 0, 1.8, 0.56],
  ['study', 'chair', 7.3, 2.48, 180, 0.49, 0.48],
  ['study', 'daybed', 8.58, 2.74, 90, 1.7, 0.96],
  ['study', 'shelf', 8.32, 3.7, 180, 1.75, 0.41],
  ['master', 'bed', 8.03, 6.17, -90, 1.8, 2.12],
  ['master', 'wardrobe', 8.27, 4.32, 0, 1.83, 0.52],
  ['master', 'side', 8.94, 4.97, 0, 0.41, 0.4],
  ['master', 'side', 8.94, 7.37, 0, 0.41, 0.4],
  ['bedroom', 'bed', 4.15, 6.54, 180, 1.19, 2.08],
  ['bedroom', 'wardrobe', 4.27, 5.04, 0, 1.32, 0.48],
  ['bedroom', 'desk', 5.61, 7.27, -90, 0.65, 0.4],
  ['bedroom', 'stool', 5.35, 7.14, 0, 0.36, 0.36],
  ['balcony', 'washer', 0.55, 7.99, 0, 0.64, 0.62],
  ['balcony', 'plant', 2.96, 8.3, 0, 0.48, 0.48],
];

// Proposed equipment positions; these can be surveyed independently of the walls.
const sourceAnchors = {
  living_light: [1.36, 0.97, 5.63],
  living_curtain: [1.83, 0.85, 8.56],
  living_ac: [0.32, 1.02, 5.18],
  dining_light: [2.34, 1.02, 2.91],
  entry_light: [1.04, 0.83, 0.88],
  kitchen_light: [3.38, 0.93, 1.08],
  bath_light: [5.7, 0.91, 3.01],
  study_light: [6.79, 0.92, 1.98],
  study_plug: [7.8, 0.83, 1.91],
  master_light: [7.21, 0.92, 5.11],
  master_curtain: [8.23, 0.84, 7.61],
  master_ac: [9.06, 1.05, 5.09],
  bedroom_light: [4.94, 0.9, 5.65],
  balcony_light: [1.68, 0.89, 8.29],
  balcony_temp: [0.55, 0.94, 8.0],
  balcony_humidity: [2.87, 0.79, 8.2],
};

const ledges = [
  [4.95, 0.61, 0.74, 1.64],
  [4.03, 8.55, 0.81, 1.52],
  [6.61, 8.2, 1.61, 0.66],
  [9.23, 8.42, 0.37, 1.14],
];
export const curtainRails = { living: [0.67, 8.61, 2.36], master: [7.55, 7.61, 1.44] };
export const referencePlan = { footprint: sourceFootprint, rooms: sourceRooms, walls, furniture, ledges };

// xHome = width - xReference. Use the same transform for scene geometry,
// vector linework, and the world-space coordinates used by labels and picking.
export const homeFrame = { offsetX: calibration.size[0], scaleX: -1 };
const homeX = (x) => homeFrame.offsetX + homeFrame.scaleX * x;
const homePoint = ([x, z]) => [homeX(x), z];
export const footprint = sourceFootprint.map(homePoint);
export const rooms = sourceRooms.map((room) => ({
  ...room, label: homePoint(room.label), polygon: room.polygon.map(homePoint),
}));
export const anchors = Object.fromEntries(
  Object.entries(sourceAnchors).map(([id, [x, y, z]]) => [id, [homeX(x), y, z]]),
);

export function containsPoint(points, x, z) {
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [ax, az] = points[i], [bx, bz] = points[j];
    if (az > z !== bz > z && x < ((bx - ax) * (z - az)) / (bz - az) + ax) inside = !inside;
  }
  return inside;
}
export const roomAt = (x, z) => rooms.find(room => containsPoint(room.polygon, x, z));
