// Fibre shaders. Every fibre lives in one merged geometry; its state is one texel of uState:
//   r = visibility (truth glass, or a false edge shown), g = core fill 0..1 (captured / run progress),
//   b = highlight (hover, focus) or, in dye mode, "governance knows this edge", a = dye fill (-1 = none).

const COMMON_VERT = /* glsl */ `
  attribute float aT;
  attribute float aId;
  attribute float aFalse;
  attribute float aInd;
  uniform sampler2D uState;
  varying float vT;
  varying float vFalse;
  varying float vInd;
  varying vec4 vS;
  varying vec3 vWorld;
  varying vec3 vNormal;
  varying vec3 vView;
  void main() {
    vT = aT;
    vFalse = aFalse;
    vInd = aInd;
    vS = texelFetch(uState, ivec2(int(aId + 0.5), 0), 0);
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorld = wp.xyz;
    vNormal = normalize(mat3(modelMatrix) * normal);
    vView = normalize(cameraPosition - wp.xyz);
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`;

export const SHEATH = {
  vertexShader: COMMON_VERT,
  fragmentShader: /* glsl */ `
    uniform vec3 uLens;      // x, z, radius
    uniform float uLensOn;
    uniform float uDim;
    uniform float uMode;
    uniform vec3 uCobalt;
    uniform vec3 uBody;      // theme: glass body, refractive rim, highlight tint, base opacity
    uniform vec3 uRim;
    uniform vec3 uHi;
    uniform float uBase;
    varying float vT;
    varying float vFalse;
    varying float vInd;
    varying vec4 vS;
    varying vec3 vWorld;
    varying vec3 vNormal;
    varying vec3 vView;
    void main() {
      vec3 n = normalize(vNormal);
      float ndv = abs(dot(n, vView));
      float fres = pow(1.0 - ndv, 2.2);
      vec3 L = normalize(vec3(-0.35, 1.0, 0.4));
      float spec = pow(max(dot(n, normalize(L + vView)), 0.0), 90.0);
      // inside the lens the world is what the catalog believes: uncaptured truth is not there
      float d = distance(vWorld.xz, uLens.xy);
      float inLens = uLensOn * (1.0 - smoothstep(uLens.z - 0.25, uLens.z, d));
      float known = step(0.5, vS.g) * step(uMode, 0.5);
      float vis = vS.r * mix(1.0, known, inLens);
      if (vFalse > 0.5) vis *= step(0.5, vS.g);       // a false edge exists only while it is captured
      if (vInd > 0.5 && fract(vT * 26.0) > 0.55) discard; // indirect flows (filters, group-bys) are dotted
      if (vis < 0.01) discard;
      vec3 rim = mix(uRim, uCobalt, 0.45 * known);
      vec3 col = mix(uBody, rim, fres) + spec * 1.4;
      col = mix(col, uHi, vS.b * 0.55 * step(uMode, 1.5));
      float a = (uBase + 0.7 * fres + spec + vS.b * 0.4) * vis * uDim;
      gl_FragColor = vec4(col, clamp(a, 0.0, 1.0));
      #include <colorspace_fragment>
    }
  `,
};

export const CORE = {
  vertexShader: COMMON_VERT,
  fragmentShader: /* glsl */ `
    uniform float uTime;
    uniform float uMode;     // 0 captured lineage, 1 run replay, 2 PII dye
    uniform float uMotion;
    uniform vec3 uCobalt;
    uniform vec3 uFalseCol;
    uniform vec3 uDye;
    uniform vec3 uInk;
    uniform vec3 uLens;
    uniform float uLensOn;
    varying float vT;
    varying float vFalse;
    varying float vInd;
    varying vec4 vS;
    varying vec3 vWorld;
    varying vec3 vNormal;
    varying vec3 vView;
    void main() {
      float fill = uMode > 1.5 ? vS.a : vS.g;
      if (fill <= 0.0 || vT > fill) discard;
      if (vInd > 0.5 && fract(vT * 26.0) > 0.55) discard;
      vec3 base;
      if (uMode < 0.5) base = mix(uCobalt, uFalseCol, vFalse);
      else if (uMode < 1.5) base = uInk;
      else base = mix(uDye, uCobalt, vS.b);
      vec3 n = normalize(vNormal);
      float ndv = abs(dot(n, vView));
      float glint = pow(fract(vT * 5.0 - uTime * 0.55 * uMotion), 7.0);
      float head = smoothstep(fill - 0.06, fill, vT) * step(fill, 0.995); // bright leading edge while filling
      vec3 col = base * (0.62 + 0.5 * ndv) + vec3(1.0) * (glint * 0.55 + head * 0.8) * (0.4 + 0.6 * ndv);
      gl_FragColor = vec4(col, 1.0);
      #include <colorspace_fragment>
    }
  `,
};

export const BEAM = {
  vertexShader: /* glsl */ `
    varying float vY;
    varying vec3 vN;
    varying vec3 vV;
    void main() {
      vY = uv.y;
      vec4 wp = modelMatrix * vec4(position, 1.0);
      vN = normalize(mat3(modelMatrix) * normal);
      vV = normalize(cameraPosition - wp.xyz);
      gl_Position = projectionMatrix * viewMatrix * wp;
    }
  `,
  fragmentShader: /* glsl */ `
    uniform vec3 uCol;
    uniform float uOpacity;
    varying float vY;
    varying vec3 vN;
    varying vec3 vV;
    void main() {
      float edge = pow(1.0 - abs(dot(normalize(vN), vV)), 1.6);
      float a = (0.05 + 0.35 * edge) * smoothstep(0.0, 0.25, vY) * (0.35 + 0.65 * vY) * uOpacity;
      gl_FragColor = vec4(uCol, a);
      #include <colorspace_fragment>
    }
  `,
};
