import * as T from 'three';

// Use view-space normals and depth for strokes. The lighting texture, wood
// grain, room selection and moving light pools must never become outlines.
export function createInkPass(renderer, scene, camera, apartment, toSun) {
  const solidLayer = 1;
  apartment.traverse((object) => {
    if (object.isMesh && !object.material.transparent) object.layers.enable(solidLayer);
  });
  const target = new T.WebGLRenderTarget(1, 1, {
    minFilter: T.LinearFilter,
    magFilter: T.LinearFilter,
    depthTexture: new T.DepthTexture(1, 1, T.UnsignedShortType),
  });
  const normals = new T.MeshNormalMaterial();
  const uniforms = {
    normalsMap: { value: target.texture },
    depthMap: { value: target.depthTexture },
    stepUV: { value: new T.Vector2() },
    clipToWorld: { value: new T.Matrix4() },
    viewToWorld: { value: camera.matrixWorld },
    depthRange: { value: camera.far - camera.near },
    sun: { value: toSun },
    ink: { value: new T.Color(0x30444b) },
  };
  const material = new T.ShaderMaterial({
    uniforms, transparent: true, depthTest: false, depthWrite: false, toneMapped: false,
    vertexShader: `
      varying vec2 uvScreen;
      void main() {
        uvScreen = position.xy * .5 + .5;
        gl_Position = vec4(position.xy, 0., 1.);
      }`,
    fragmentShader: `
      uniform sampler2D normalsMap, depthMap;
      uniform vec2 stepUV;
      uniform mat4 clipToWorld, viewToWorld;
      uniform float depthRange;
      uniform vec3 sun, ink;
      varying vec2 uvScreen;
      void main() {
        vec2 dx = vec2(stepUV.x, 0.), dy = vec2(0., stepUV.y);
        vec4 c = texture2D(normalsMap, uvScreen);
        vec4 l = texture2D(normalsMap, uvScreen-dx), r = texture2D(normalsMap, uvScreen+dx);
        vec4 b = texture2D(normalsMap, uvScreen-dy), t = texture2D(normalsMap, uvScreen+dy);
        float z = texture2D(depthMap, uvScreen).r;
        // A flat sloping face has zero second derivative. Only the foreground
        // side of a depth break gets this heavier stroke.
        float zx = texture2D(depthMap, uvScreen-dx).r + texture2D(depthMap, uvScreen+dx).r;
        float zy = texture2D(depthMap, uvScreen-dy).r + texture2D(depthMap, uvScreen+dy).r;
        float lip = smoothstep(.045, .23, (max(zx, zy) - 2.*z) * depthRange);
        float diff = max(max(length(l.rgb-c.rgb), length(r.rgb-c.rgb)),
                         max(length(b.rgb-c.rgb), length(t.rgb-c.rgb)));
        float fold = smoothstep(.15, .56, diff);
        float rim = 1.-min(min(l.a, r.a), min(b.a, t.a));
        float stroke = max(.82*rim, max(.57*lip, .39*fold));

        vec3 normal = mat3(viewToWorld) * normalize(c.rgb * 2.-1.);
        vec3 world = (clipToWorld * vec4(uvScreen*2.-1., z*2.-1., 1.)).xyz;
        float phase = dot(world, vec3(6., 8., 5.3));
        float width = max(fwidth(phase), .001);
        float graphite = 1.-smoothstep(.045, .045+width, abs(fract(phase)-.5));
        float shadedSide = (1.-smoothstep(-.24, .37, dot(normal, sun))) *
                           (1.-smoothstep(.50, .83, normal.y));
        float hatch = .23 * graphite * shadedSide * (1.-smoothstep(.24, .53, width));
        gl_FragColor = vec4(ink, c.a * max(stroke, hatch));
        #include <colorspace_fragment>
      }`,
  });
  const triangle = new T.BufferGeometry();
  triangle.setAttribute('position', new T.Float32BufferAttribute([-1,-1,0, 3,-1,0, -1,3,0], 3));
  const screen = new T.Scene(), screenCamera = new T.Camera();
  const quad = new T.Mesh(triangle, material);
  quad.frustumCulled = false;
  screen.add(quad);
  const pixels = new T.Vector2();
  return {
    resize(width, height) {
      renderer.getDrawingBufferSize(pixels);
      target.setSize(pixels.x, pixels.y);
      uniforms.stepUV.value.set(0.88 / width, 0.88 / height);
    },
    draw() {
      const mask = camera.layers.mask;
      camera.layers.set(solidLayer);
      scene.overrideMaterial = normals;
      renderer.setRenderTarget(target);
      renderer.render(scene, camera);
      scene.overrideMaterial = null;
      camera.layers.mask = mask;
      renderer.setRenderTarget(null);
      uniforms.clipToWorld.value.multiplyMatrices(camera.matrixWorld, camera.projectionMatrixInverse);
      renderer.autoClear = false;
      renderer.render(screen, screenCamera);
      renderer.autoClear = true;
    },
  };
}
