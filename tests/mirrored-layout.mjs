import assert from 'node:assert/strict';
import { test } from 'node:test';
import { anchors, rooms, roomAt } from '../web/plan.js';

test('right-hand entrance and balcony, left-hand study and main bedroom', () => {
  const landmarks = [
    [8.38, 1.32, 'entry'], [6.22, 1.48, 'kitchen'], [4.14, 2.66, 'bath'],
    [1.71, 2.83, 'study'], [7.34, 3.28, 'dining'], [1.73, 5.91, 'master'],
    [4.76, 6.23, 'bedroom'], [7.75, 6.20, 'living'], [7.83, 8.26, 'balcony'],
    [1.25, 8.26, undefined], [1.25, 0.25, undefined],
  ];
  for (const [x, z, expected] of landmarks) assert.equal(roomAt(x, z)?.id, expected);
  for (const room of rooms) assert.equal(roomAt(...room.label)?.id, room.id);
});

test('device IDs still belong to the correct physical positions after reflection', () => {
  assert.equal(Object.keys(anchors).length, 16);
  for (const [id, [x, , z]] of Object.entries(anchors)) {
    const placement = id === 'living_curtain' ? 'balcony' : id.split('_')[0];
    assert.equal(roomAt(x, z)?.id, placement, id);
  }
  assert.ok(Math.abs(anchors.living_ac[0] - 9.08) < 1e-9);
  assert.ok(Math.abs(anchors.master_ac[0] - 0.34) < 1e-9);
});
