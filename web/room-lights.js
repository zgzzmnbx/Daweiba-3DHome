import * as T from 'three';
import { anchors, calibration, rooms, roomAt } from './plan.js';

// The mask and the light sources are both in the mirrored home's world coordinates.
// A single lookup per surface keeps adjacent rooms independent, including instanced furniture.
export function createRoomLighting() {
  const width = calibration.size[0], depth = calibration.size[1];
  const size = 192;
  const ids = new Uint8Array(size * size);
  for (let z = 0; z < size; z++) {
    for (let x = 0; x < size; x++) {
      const room = roomAt((x + 0.5) * width / size, (z + 0.5) * depth / size);
      ids[z * size + x] = room ? rooms.indexOf(room) + 1 : 0;
    }
  }
  const mask = new T.DataTexture(ids, size, size, T.RedFormat);
  mask.needsUpdate = true;
  const lamps = rooms.map(({ id }) => {
    const [x, , z] = anchors[id + '_light'];
    const y = id === 'study' ? 1.28 : id === 'bath' ? 1.65 : 2.18;
    return new T.Vector4(x, y, z, 0);
  });
  const night = { value: 0 };
  const spill = { value: 0 };
  const roomSize = new T.Vector2(width, depth);
  const indices = Object.fromEntries(rooms.map((room, i) => [room.id, i]));

  function apply(material, emission = 0, layerOffset = new T.Vector3()) {
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, {
        roomMask: { value: mask }, roomSize: { value: roomSize }, roomLamps: { value: lamps },
        isNight: night, balconySpill: spill, emission: { value: emission },
        layerOffset: { value: layerOffset },
      });
      shader.vertexShader = 'varying vec3 housePosition;\nuniform vec3 layerOffset;\n' + shader.vertexShader.replace(
        '#include <project_vertex>', `#include <project_vertex>
        vec4 houseVertex = vec4(transformed, 1.0);
        #ifdef USE_INSTANCING
          houseVertex = instanceMatrix * houseVertex;
        #endif
        housePosition = (modelMatrix * houseVertex).xyz - layerOffset;`,
      );
      shader.fragmentShader = `
        uniform sampler2D roomMask;
        uniform vec2 roomSize;
        uniform vec4 roomLamps[${rooms.length}];
        uniform float isNight, balconySpill, emission;
        varying vec3 housePosition;
        float lampIrradiance(vec4 lamp, vec3 n) {
          vec3 delta = lamp.xyz - housePosition;
          float d2 = max(dot(delta, delta), 0.02);
          float incidence = max(dot(n, delta * inversesqrt(d2)), 0.0);
          return lamp.w * (0.78 + 4.25 * incidence) / (1.0 + 0.71 * d2);
        }
      ` + shader.fragmentShader.replace('#include <opaque_fragment>', `
        if (isNight > 0.5) {
          vec3 faceNormal = inverseTransformDirection(normal, viewMatrix);
          vec2 uvRoom = (housePosition.xz + faceNormal.xz * 0.025) / roomSize;
          if (all(greaterThanEqual(uvRoom, vec2(0.0))) && all(lessThanEqual(uvRoom, vec2(1.0)))) {
            int index = int(floor(texture2D(roomMask, uvRoom).r * 255.0 + 0.5)) - 1;
            if (index >= 0) {
              vec4 lamp = roomLamps[index];
              float light = lampIrradiance(lamp, faceNormal);
              // The living and dining areas and entry share an uninterrupted volume.
              if (index == ${indices.living} || index == ${indices.dining} || index == ${indices.entry}) {
                light = lampIrradiance(roomLamps[${indices.living}], faceNormal)
                      + lampIrradiance(roomLamps[${indices.dining}], faceNormal)
                      + lampIrradiance(roomLamps[${indices.entry}], faceNormal);
              }
              float spill = index == ${indices.balcony} ? balconySpill : 0.0;
              vec3 warm = vec3(1.0, 0.54, 0.23);
              outgoingLight += diffuseColor.rgb * warm * (light + spill * 0.22);
              outgoingLight += emission * warm * (lamp.w + spill) * (0.67 + 0.33 * clamp(housePosition.y, 0.0, 1.0));
            }
          }
        }
        #include <opaque_fragment>`);
    };
    // The program is shared. Glazing and opal lamp shades have distinct emission uniforms.
    material.customProgramCacheKey = () => 'julong-room-lighting-v2';
  }

  function update(devices) {
    for (let i = 0; i < rooms.length; i++) {
      const lights = devices.filter(d => d.room === rooms[i].id && d.kind === 'light' && d.bound && d.online && d.on === true);
      lamps[i].w = lights.reduce((best, d) => Math.max(best, T.MathUtils.clamp((d.value ?? 100) / 100, 0, 1)), 0);
    }
    const curtain = devices.find(d => d.id === 'living_curtain')
      || devices.find(d => d.room === 'living' && d.kind === 'cover' && d.bound);
    const openness = curtain?.bound && curtain.online && Number.isFinite(curtain.value) ? curtain.value / 100 : 0;
    spill.value = lamps[indices.living].w * T.MathUtils.clamp(openness, 0, 1);
  }
  return { apply, update, power: id => lamps[indices[id]].w, setNight(on) { night.value = on ? 1 : 0; } };
}
