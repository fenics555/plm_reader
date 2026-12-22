/* widget3d.js — V247: минимальный WebGL-вьювер .s3d для карточки `/plm/` и виджета
 * WordPress. Один код на обе среды: `MESH3D.render(canvas, data)`.
 * data: {verts:[[x,y,z],…], faces:[[i,j,k],…], lines:[[i,…],…], bbox:{min,max}}.
 * Мышь: тянуть = вращение (trackball-кватернион), колесо = плавный зум к курсору,
 * двойной клик = сброс. wire=true — сетка.
 * V255: `MESH3D.decode(blob)` — читает S3D1..S3D4 (эквивалент mesh_codec.decode;
 * zlib через async DecompressionStream). S3D4: инстансы/состояния-разнесёнки
 * (base_tf ∘ delta(t), вершина → инстанс по первой грани), UI «Разнести» +
 * ползунок 0–100% + выбор состояния; кнопки видов: Изометрия/Спереди/Сверху/Справа.
 * Никаких внешних библиотек.
 */
(function (global) {
  'use strict';

  // ── кватернионы (trackball-камера и tf инстансов; tf = [px,py,pz, ax,ay,az, angle]) ──
  function qMul(a, b) {
    return [a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
            a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
            a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
            a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]];
  }
  function qAxis(ax, ay, az, ang) {
    var L = Math.sqrt(ax * ax + ay * ay + az * az);
    if (!L || !ang) return [0, 0, 0, 1];
    var s = Math.sin(ang / 2) / L;
    return [ax * s, ay * s, az * s, Math.cos(ang / 2)];
  }
  function qRot(q, v) {
    var w = q[3], x = q[0], y = q[1], z = q[2];
    var tx = 2 * (y * v[2] - z * v[1]), ty = 2 * (z * v[0] - x * v[2]), tz = 2 * (x * v[1] - y * v[0]);
    return [v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx];
  }
  function qMat(q) { // мат3 (column-major) для GLSL uniform
    var x = q[0], y = q[1], z = q[2], w = q[3];
    return [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)];
  }
  function mulM(m, v) {
    return [m[0] * v[0] + m[3] * v[1] + m[6] * v[2],
            m[1] * v[0] + m[4] * v[1] + m[7] * v[2],
            m[2] * v[0] + m[5] * v[1] + m[8] * v[2]];
  }
  var ID3 = [1, 0, 0, 0, 1, 0, 0, 0, 1];
  function cross3(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function qFromM3(m) { // m — стандартный (row-major) поворот, тот же что даёт qRot
    var T = m[0] + m[4] + m[8];
    if (T > 0) { var s = Math.sqrt(1 + T) * 2; return [(m[7] - m[5]) / s, (m[2] - m[6]) / s, (m[3] - m[1]) / s, s / 4]; }
    if (m[0] > m[4] && m[0] > m[8]) { var s1 = Math.sqrt(1 + m[0] - m[4] - m[8]) * 2; return [s1 / 4, (m[1] + m[3]) / s1, (m[2] + m[6]) / s1, (m[5] - m[7]) / s1]; }
    if (m[4] > m[8]) { var s2 = Math.sqrt(1 + m[4] - m[0] - m[8]) * 2; return [(m[1] + m[3]) / s2, s2 / 4, (m[5] + m[7]) / s2, (m[2] - m[6]) / s2]; }
    var s3 = Math.sqrt(1 + m[8] - m[0] - m[4]) * 2; return [(m[2] + m[6]) / s3, (m[5] + m[7]) / s3, s3 / 4, (m[3] - m[1]) / s3];
  }
  function qLookAt(f, up) {
    var L = Math.hypot(f[0], f[1], f[2]); f = [f[0] / L, f[1] / L, f[2] / L];
    var r = cross3(f, up), rl = Math.hypot(r[0], r[1], r[2]); r = [r[0] / rl, r[1] / rl, r[2] / rl];
    var u = cross3(r, f), n = cross3(r, u);
    return qFromM3([r[0], r[1], r[2], u[0], u[1], u[2], n[0], n[1], n[2]]);
  }

  // ── декодер S3D1..S3D4 (эквивалент mesh_codec.decode): varint + zlib(DEF) async ──
  function varlen(u8, i) {
    var val = 0, shift = 0;
    for (;;) {
      var b = u8[i]; i++;
      val += (b & 0x7F) * Math.pow(2, shift);
      if (!(b & 0x80)) return [val, i];
      shift += 7;
      if (shift > 49) throw new Error('varint повреждён');
    }
  }
  function parseBody(magic, flag, mins, span, nV, nF, nL, nC, nG, nI, nS, nFI, body, size) {
    var d = new DataView(body.buffer, body.byteOffset, body.byteLength);
    var p = 0, verts = [], faces = [], lines = [], colors = [], groups = [], insts = [], states = [], fInst = [];
    function vl() { var r = varlen(body, p); p = r[1]; return r[0]; }
    var center = [mins[0] + span[0] / 2, mins[1] + span[1] / 2, mins[2] + span[2] / 2];
    var step = [span[0] / 65535, span[1] / 65535, span[2] / 65535];
    for (var k = 0; k < nV; k++) {
      if (flag === 2) {
        verts.push([d.getFloat32(p, true), d.getFloat32(p + 4, true), d.getFloat32(p + 8, true)]); p += 12;
      } else {
        var v = [];
        for (var a = 0; a < 3; a++) { var qi = d.getInt16(p + a * 2, true); v.push(center[a] + qi * step[a]); }
        verts.push(v); p += 6;
      }
    }
    for (var f = 0; f < nF; f++) faces.push([vl(), vl(), vl()]);
    for (var l = 0; l < nL; l++) { var ll = vl(), arr = []; for (var z2 = 0; z2 < ll; z2++) arr.push(vl()); lines.push(arr); }
    for (var c = 0; c < nC; c++) { colors.push([body[p], body[p + 1], body[p + 2]]); p += 3; }
    if (nG) for (var g = 0; g < nF; g++) groups.push(vl());
    for (var i2 = 0; i2 < nI; i2++) {
      var ln = vl(), tf = [];
      insts.push({ name: new TextDecoder('utf-8').decode(body.subarray(p, p + ln)), size: ln }); p += ln;
      for (var j = 0; j < 7; j++) tf.push(d.getFloat32(p + j * 4, true)); p += 28;
      insts[i2].tf = tf;
    }
    for (var s = 0; s < nS; s++) {
      var l2 = vl(), ents = [];
      var nm = new TextDecoder('utf-8').decode(body.subarray(p, p + l2)); p += l2;
      var cnt = vl();
      for (var e = 0; e < cnt; e++) {
        var ei = vl(), tf2 = [];
        for (var j2 = 0; j2 < 7; j2++) tf2.push(d.getFloat32(p + j2 * 4, true)); p += 28;
        ents.push({ inst: ei, tf: tf2 });
      }
      states.push({ name: nm, entries: ents });
    }
    for (var fi = 0; fi < nFI; fi++) { var x = vl(); fInst.push(x % 2 ? -Math.floor(x / 2) : Math.floor(x / 2)); }
    return { flag: flag, magic: magic, size: size,
      bbox: { min: mins, max: [mins[0] + span[0], mins[1] + span[1], mins[2] + span[2]] },
      verts: verts, faces: faces, lines: lines, colors: colors, groups: groups,
      instances: insts, explode_states: states, face_inst: fInst };
  }
  function decodeBlob(blob) {
    var u8 = blob instanceof Uint8Array ? blob : new Uint8Array(blob);
    if (u8.length < 29) return Promise.reject(new Error('не .s3d: нет магии S3D1/S3D2/S3D3/S3D4'));
    var magic = String.fromCharCode(u8[0], u8[1], u8[2], u8[3]);
    if (magic !== 'S3D1' && magic !== 'S3D2' && magic !== 'S3D3' && magic !== 'S3D4')
      return Promise.reject(new Error('не .s3d: нет магии S3D1/S3D2/S3D3/S3D4'));
    var flag = u8[4];
    if (flag !== 1 && flag !== 2) return Promise.reject(new Error('неизвестный флаг кодека: ' + flag));
    var d = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
    var mins = [d.getFloat32(5, true), d.getFloat32(9, true), d.getFloat32(13, true)];
    var span = [d.getFloat32(17, true), d.getFloat32(21, true), d.getFloat32(25, true)];
    var i = 29, r, nV, nF, nL, nC = 0, nG = 0, nI = 0, nS = 0, nFI = 0;
    r = varlen(u8, i); nV = r[0]; i = r[1];
    r = varlen(u8, i); nF = r[0]; i = r[1];
    r = varlen(u8, i); nL = r[0]; i = r[1];
    if (magic === 'S3D4') {
      r = varlen(u8, i); nC = r[0]; i = r[1]; r = varlen(u8, i); nG = r[0]; i = r[1];
      r = varlen(u8, i); nI = r[0]; i = r[1]; r = varlen(u8, i); nS = r[0]; i = r[1];
      r = varlen(u8, i); nFI = r[0]; i = r[1];
    } else {
      if (magic !== 'S3D1') { r = varlen(u8, i); nC = r[0]; i = r[1]; }
      if (magic === 'S3D3') { r = varlen(u8, i); nG = r[0]; i = r[1]; }
    }
    var payload = u8.subarray(i);
    if (!payload.length) return Promise.resolve(parseBody(magic, flag, mins, span, nV, nF, nL, nC, nG, nI, nS, nFI, new Uint8Array(0), u8.length));
    if (typeof DecompressionStream === 'undefined')
      return Promise.reject(new Error('payload zlib: нет DecompressionStream — payload не разжать'));
    var ds = new DecompressionStream('deflate');
    return new Response(new Blob([payload]).stream().pipeThrough(ds)).arrayBuffer().then(function (ab) {
      return parseBody(magic, flag, mins, span, nV, nF, nL, nC, nG, nI, nS, nFI, new Uint8Array(ab), u8.length);
    });
  }

  function render(canvas, data, opts) {
    opts = opts || {};
    var gl = canvas.getContext && canvas.getContext('webgl');
    if (!gl || !data || !data.verts || !data.verts.length) {
      var p2d = render2d(canvas, data, opts);
      if (p2d) return p2d;
      var p = canvas.parentNode;
      if (p) p.textContent = '3D недоступно: ' + (data && data.error ? data.error : 'нет WebGL или нет сетки');
      return null;
    }
    var W = 0, H = 0;
    function fit() {
      var rect = canvas.getBoundingClientRect();
      var w = Math.round(rect.width * (window.devicePixelRatio || 1)), h = Math.round(rect.height * (window.devicePixelRatio || 1));
      if (w < 2 || h < 2) return false;
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      W = w; H = h;
      return true;
    }
    var mins = data.bbox.min, maxs = data.bbox.max;
    var c = [(mins[0] + maxs[0]) / 2, (mins[1] + maxs[1]) / 2, (mins[2] + maxs[2]) / 2];
    var span = Math.max(1e-6, maxs[0] - mins[0], maxs[1] - mins[1], maxs[2] - mins[2]);
    var zoom = 1, off = [0, 0, 0], wire = !!opts.wire, mode = opts.mode || (wire ? 'wire' : 'fill');
    var extF = 1, ccT = [0, 0, 0];
  // Стартовый ракурс: ось Z (главный цилиндр) — вертикально вверх, классический изометрический
  // наклон на зрителя (как заводской рендер 23-1017GRI). qLookAt(f, up): f — направление взгляда
  // камеры, up — мировое направление, которое должно выглядеть вертикально на экране.
  var ET_F = [-0.5773503, -0.5773503, -0.5773503];      // камера с (+1,+1,+1), смотрит вниз
  var ET_UP = [0, 0, 1];
  // qFromM3 трактует базис камеры как row-major, а qMat/GL применяет его транспонированным:
  // без сопряжения ракурс зеркальный (ось Z уходит в 45° вместо вертикали).
  function qConj(q) { return [-q[0], -q[1], -q[2], q[3]]; }
  var q0 = qConj(qLookAt(ET_F, ET_UP));
    var q = q0.slice();
    var VIEW_Q = {
      iso: q0.slice(),                            // Изометрия: тот же эталонный ракурс
      front: qConj(qLookAt([0, -1, 0], ET_UP)),   // Спереди (камера со стороны +Y)
      top: qConj(qLookAt([0, 0, -1], [0, -1, 0])), // Сверху (камера со стороны +Z)
      right: qConj(qLookAt([-1, 0, 0], ET_UP))    // Справа (камера со стороны +X)
    };
    var target = null, raf = null;

    var vs = 'attribute vec3 p; attribute vec3 col;' +
      'varying vec3 vcol; uniform float zoom, sc, bias; uniform mat3 rotM; uniform vec3 off;' +
      'void main(){ vec3 r=rotM*p; vec3 t=r+off;' +
      'gl_Position=vec4(t.x*zoom*sc, t.y*zoom*sc, t.z*zoom*sc-bias,1.0); vcol=col; gl_PointSize=3.5; }';
    var fs = 'precision mediump float; varying vec3 vcol; void main(){ gl_FragColor=vec4(vcol,1.0); }';
    function sh(t, src) {
      var s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s); return s;
    }
    var prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, vs));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(prog); gl.useProgram(prog);
    var uZoom = gl.getUniformLocation(prog, 'zoom'),
        uSc = gl.getUniformLocation(prog, 'sc'),
        uBias = gl.getUniformLocation(prog, 'bias'),
        uRotM = gl.getUniformLocation(prog, 'rotM'),
        uOff = gl.getUniformLocation(prog, 'off');
    var aP = gl.getAttribLocation(prog, 'p'), aC = gl.getAttribLocation(prog, 'col');
    gl.enableVertexAttribArray(aP); gl.enableVertexAttribArray(aC);
    gl.clearColor(0.933, 0.949, 0.965, 1.0);
    if (opts.bg) {
      var hx = String(opts.bg).replace('#', '');
      gl.clearColor(parseInt(hx.substr(0, 2), 16) / 255, parseInt(hx.substr(2, 4), 16) / 255,
                    parseInt(hx.substr(4, 6), 16) / 255, 1.0);
    }
    gl.enable(gl.DEPTH_TEST);
    gl.depthFunc(gl.LEQUAL);

    var nvBase = data.verts.map(function (v) {
      return [(v[0] - c[0]) / span, (v[1] - c[1]) / span, (v[2] - c[2]) / span];
    });

    // S3D4: вершина относится к инстансу по первой его грани (face_inst → inst, -1 = корень)
    var insts = data.instances || [], states = data.explode_states || [];
  var stateIdx = 0, pct = 0, exploded = false, vInst = null, cache = null;
  var pref = -1, base = -1;
  for (var si = 0; si < states.length; si++) {
    var snm = String(states[si].name || '').toUpperCase();
    if (pref < 0 && /^(KATALOG|КАТАЛОГ)/.test(snm)) pref = si;
    if (base < 0 && (snm === 'BASE' || snm.indexOf('ПО УМОЛЧАНИЮ') >= 0)) base = si;
  }
  stateIdx = pref >= 0 ? pref : (base >= 0 ? base : 0);
    if (insts.length) {
      var faces0 = data.faces || [], fInst0 = data.face_inst || [];
      vInst = new Array(data.verts.length).fill(-1);
      for (var f0 = 0; f0 < faces0.length; f0++) {
        var ii0 = fInst0[f0];
        if (ii0 === undefined) continue;
        for (var k0 = 0; k0 < 3; k0++) {
          var vi = faces0[f0][k0];
          if (vInst[vi] === -1) vInst[vi] = ii0;
        }
      }
    }
    function tfPart(tf, t) {
      var L = Math.sqrt(tf[3] * tf[3] + tf[4] * tf[4] + tf[5] * tf[5]);
      var R = L && t ? qMat(qAxis(tf[3], tf[4], tf[5], tf[6] * t)) : ID3;
      // tf — полное аффинное преобразование мировой вершины: v' = R(t)·v + t·p.
      // Вершины нормализованы вокруг центра bbox, поэтому перевод должен включать
      // плечо R(t)·c − c, иначе поворот крутит деталь вокруг центра сцены и она
      // уезжает вбок от своей оси.
      var piv = mulM(R, c);
      return {
        R: R,
        p: [(tf[0] * t + piv[0] - c[0]) / span, (tf[1] * t + piv[1] - c[1]) / span, (tf[2] * t + piv[2] - c[2]) / span]
      };
    }
    function mulM3(a, b) { // mat3 column-major (семантика mulM)
      var r = [0, 0, 0, 0, 0, 0, 0, 0, 0];
      for (var j = 0; j < 3; j++) for (var k = 0; k < 3; k++) {
        var s = 0;
        for (var i = 0; i < 3; i++) s += a[3 * i + k] * b[3 * j + i];
        r[3 * j + k] = s;
      }
      return r;
    }
    function invM3(m) { // adjugate/det в той же семантике
      var d = m[0] * (m[4] * m[8] - m[7] * m[5]) - m[3] * (m[1] * m[8] - m[7] * m[2]) + m[6] * (m[1] * m[5] - m[4] * m[2]);
      if (!d) return [1, 0, 0, 0, 1, 0, 0, 0, 1];
      var c00 = m[4] * m[8] - m[7] * m[5], c01 = m[7] * m[2] - m[1] * m[8], c02 = m[1] * m[5] - m[4] * m[2],
          c10 = m[6] * m[5] - m[3] * m[8], c11 = m[0] * m[8] - m[6] * m[2], c12 = m[3] * m[2] - m[0] * m[5],
          c20 = m[3] * m[7] - m[6] * m[4], c21 = m[6] * m[1] - m[0] * m[7], c22 = m[0] * m[4] - m[3] * m[1];
      return [c00 / d, c01 / d, c02 / d, c10 / d, c11 / d, c12 / d, c20 / d, c21 / d, c22 / d];
    }
    function buildNv(t) {
      if (!insts.length || !t) return nvBase; // nvBase уже в мировых координатах сборки
      var ents = {};
      if (states[stateIdx]) states[stateIdx].entries.forEach(function (e) { ents[e.inst] = e.tf; });
      cache = insts.map(function (inst, idx) {
        var d = tfPart(ents[idx] || [0, 0, 0, 0, 0, 1, 0], t);
        return { M: d.R, tr: d.p };   // вершины мировые: полное аффинное (плечо уже в d.p)
      });
      return nvBase.map(function (v, i) {
        var ii = vInst[i];
        if (ii < 0 || ii >= insts.length) return v;
        var pc = cache[ii];
        var r = mulM(pc.M, v);
        return [r[0] + pc.tr[0], r[1] + pc.tr[1], r[2] + pc.tr[2]];
      });
    }

    function draw() {
      if (!fit()) {
        if (typeof requestAnimationFrame !== 'undefined') requestAnimationFrame(draw);
        return;
      }
      gl.viewport(0, 0, W, H);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      var nv = buildNv(exploded ? pct : 0);
      // bbox сцены — от transformed-вершин (иначе 100% разнесёнка обрезается камерой)
      if (insts.length) {
        var mn = [1e9, 1e9, 1e9], mx = [-1e9, -1e9, -1e9];
        for (var bb = 0; bb < nv.length; bb++) {
          for (var ax = 0; ax < 3; ax++) {
            if (nv[bb][ax] < mn[ax]) mn[ax] = nv[bb][ax];
            if (nv[bb][ax] > mx[ax]) mx[ax] = nv[bb][ax];
          }
        }
        var ext = 0;
        for (var ax2 = 0; ax2 < 3; ax2++) { ccT[ax2] = (mn[ax2] + mx[ax2]) / 2; ext = Math.max(ext, (mx[ax2] - mn[ax2]) / 2); }
        extF = Math.min(1, 0.5 / (ext || 0.5));
        for (var bb2 = 0; bb2 < nv.length; bb2++) nv[bb2] = [nv[bb2][0] - ccT[0], nv[bb2][1] - ccT[1], nv[bb2][2] - ccT[2]];
      } else { extF = 1; ccT = [0, 0, 0]; }
      gl.uniform1f(uZoom, zoom); gl.uniform1f(uSc, 0.42 * extF);
      var aspect = W / H, Rq = qMat(q);
      // aspect делит только экранную строку матрицы (позиции 0,3,6 column-major = строка gl_Position.x),
      // не столбец модельной оси X: иначе при повороте модель растягивается («резинка»).
      var sxM = 1 / aspect, syM = 1, szM = 1;
      gl.uniformMatrix3fv(uRotM, false, new Float32Array([Rq[0] * sxM, Rq[1] * syM, Rq[2] * szM, Rq[3] * sxM, Rq[4] * syM, Rq[5] * szM, Rq[6] * sxM, Rq[7] * syM, Rq[8] * szM]));
      gl.uniform3f(uOff, off[0], off[1], off[2]);

      var faces = data.faces || [], lines = data.lines || [], groups = data.groups || [];
      var nF = faces.length;
      function rot(n) { return qRot(q, n); }
      var nrm = [], st = [];
      for (var f = 0; f < nF; f++) {
        var t = faces[f], a = t[0], b = t[1], d = t[2];
        var ux = nv[b][0] - nv[a][0], uy = nv[b][1] - nv[a][1], uz = nv[b][2] - nv[a][2];
        var vx = nv[d][0] - nv[a][0], vy = nv[d][1] - nv[a][1], vz = nv[d][2] - nv[a][2];
        var nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        var L = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
        var nn = [nx / L, ny / L, nz / L];
        nrm.push(nn);
        st.push(-rot(nn)[2]);
      }
      var adjs = new Map();
      for (var f2 = 0; f2 < nF; f2++) {
        var tf = faces[f2];
        for (var k3 = 0; k3 < 3; k3++) {
          var ea = tf[k3], eb = tf[(k3 + 1) % 3];
          var key = ea < eb ? ea + '_' + eb : eb + '_' + ea;
          var e = adjs.get(key);
          if (e) e.push(f2); else adjs.set(key, [f2]);
        }
      }
      var sel = [], ils = [], linePts = 0;
      lines.forEach(function (ln) {
        if (ln.length > 2) { ils.push(ln); linePts += ln.length; }
      });
      var COS25 = Math.cos(25 * Math.PI / 180);
      adjs.forEach(function (fl, key2) {
        var f0 = fl[0], ok = false;
        if (fl.length === 1) ok = st[f0] > 0;
        else {
          var f1 = fl[1];
          if (st[f0] * st[f1] < 0) ok = true;
          else if (st[f0] < 0 && st[f1] < 0) ok = false;
          else if (groups.length) ok = groups[f0] !== groups[f1];
          else {
            var d2 = nrm[f0][0] * nrm[f1][0] + nrm[f0][1] * nrm[f1][1] + nrm[f0][2] * nrm[f1][2];
            ok = d2 < COS25;
          }
        }
        if (ok) {
          var pr = key2.split('_');
          sel.push([Number(pr[0]), Number(pr[1])]);
          linePts += 2;
        }
      });
      var facePts = wire ? nF * 6 : nF * 3;
      var total = facePts + linePts;
      if (mode === 'pts') {
        var pb = new Float32Array(nv.length * 6);
        var o2 = 0;
        for (var pp = 0; pp < nv.length; pp++) {
          pb[o2++] = nv[pp][0]; pb[o2++] = nv[pp][1]; pb[o2++] = nv[pp][2];
          pb[o2++] = 0.11; pb[o2++] = 0.37; pb[o2++] = 0.65;
        }
        gl.bufferData(gl.ARRAY_BUFFER, pb, gl.DYNAMIC_DRAW);
        gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 24, 0);
        gl.vertexAttribPointer(aC, 3, gl.FLOAT, false, 24, 12);
        gl.uniform1f(uBias, 0);
        gl.drawArrays(gl.POINTS, 0, nv.length);
        return;
      }
      if (!total) return;

      var buf = new Float32Array(total * 6);               // pos3 + col3 на точку
      var o = 0;
      function put(i, r, g, b) {
        buf[o++] = nv[i][0]; buf[o++] = nv[i][1]; buf[o++] = nv[i][2];
        buf[o++] = r; buf[o++] = g; buf[o++] = b;
      }
      function light(nx, ny, nz) {
        var d3 = nx * 0.3 + ny * -0.5 + nz * 0.85;
        return Math.max(0.30, Math.min(1.0, Math.abs(d3)));
      }
      var colors = data.colors || [];
      for (var f3 = 0; f3 < nF; f3++) {
        var tf2 = faces[f3], a3 = tf2[0], b3 = tf2[1], d3b = tf2[2];
        var br = light(nrm[f3][0], nrm[f3][1], nrm[f3][2]);
        var cs = colors[f3], k = cs && cs[0] > 1 ? 1 / 255 : 1;
        var r0 = cs ? cs[0] * k : 0.30, g0 = cs ? cs[1] * k : 0.64, bl0 = cs ? cs[2] * k : 1.0;
        var r = r0 * br, g = g0 * br, bl = bl0 * br;
        if (!wire) {
          put(a3, r, g, bl); put(b3, r, g, bl); put(d3b, r, g, bl);
        } else {
          put(a3, 0, 0, 0); put(b3, 0, 0, 0); put(b3, 0, 0, 0);
          put(d3b, 0, 0, 0); put(d3b, 0, 0, 0); put(a3, 0, 0, 0);
        }
      }
      ils.forEach(function (ln) {
        for (var k4 = 0; k4 < ln.length; k4++) put(ln[k4], 0, 0, 0);
      });
      sel.forEach(function (pair) {
        put(pair[0], 0, 0, 0); put(pair[1], 0, 0, 0);
      });

      gl.bufferData(gl.ARRAY_BUFFER, buf, gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 24, 0);
      gl.vertexAttribPointer(aC, 3, gl.FLOAT, false, 24, 12);
      if (nF) {
        gl.uniform1f(uBias, 0);
        gl.drawArrays(wire ? gl.LINES : gl.TRIANGLES, 0, facePts);
      }
      if (linePts) {
        gl.uniform1f(uBias, 5e-4);
        gl.drawArrays(gl.LINE_STRIP, facePts, linePts);
      }
    }

    canvas.onmousedown = function (e) {
      var px = e.clientX, py = e.clientY, down = true;
      canvas.onmousemove = function (e2) {
        if (!down) return;
        var dx = e2.clientX - px, dy = e2.clientY - py; px = e2.clientX; py = e2.clientY;
        var L = Math.sqrt(dx * dx + dy * dy); if (!L) return;
        q = qMul(qAxis(dy, dx, 0, L * 0.01), q);  // trackball: накопление, без gimbal-lock
        draw();
      };
      canvas.onmouseup = function () { canvas.onmousemove = null; down = false; };
    };
    function stepZoom() {
      raf = null;
      if (!target) return;
      zoom += (target.z - zoom) * 0.3;
      for (var a = 0; a < 3; a++) off[a] += (target.o[a] - off[a]) * 0.3;
      var done = Math.abs(target.z - zoom) < 1e-4 && Math.abs(target.o[0] - off[0]) < 1e-4 &&
                 Math.abs(target.o[1] - off[1]) < 1e-4;
      draw();
      if (!done) raf = requestAnimationFrame(stepZoom);
    }
    canvas.onwheel = function (e) {
      var z2 = Math.max(0.2, Math.min(6, zoom * (e.deltaY < 0 ? 1.12 : 0.9)));
      var k = 0.42 * extF, k1 = zoom / z2 - 1;   // знак: точка под курсором остаётся на месте
      var gx = (2 * e.clientX / W - 1) / (zoom * k), gy = (1 - 2 * e.clientY / H) / (zoom * k);
      target = { z: z2, o: [off[0] + (gx - off[0]) * k1, off[1] + (gy - off[1]) * k1, off[2]] };
      if (typeof requestAnimationFrame !== 'undefined') raf = requestAnimationFrame(stepZoom);
      else { zoom = target.z; off = target.o; draw(); }
    };
    function setView(name) { q = VIEW_Q[name] || q; draw(); }
    canvas.ondblclick = function () { q = q0.slice(); zoom = 1; off = [0, 0, 0]; target = null; draw(); };

    // UI контролы S3D4 (скрыты для .prt/без инстансов); tooltip при пустых entries состояния
    var syncUi = function () {};
    if (insts.length && typeof document !== 'undefined' && canvas.parentNode) {
      var parent = canvas.parentNode, ui = document.createElement('div');
      var btn = document.createElement('button');
      btn.textContent = 'Разнести';
      btn.onclick = function () { exploded = !exploded; pct = exploded ? 1 : 0; rng.value = String(pct * 100); syncUi(); draw(); };
      ui.appendChild(btn);
      if (states.length > 1) {
        var sel = document.createElement('select');
        states.forEach(function (st, i) {
          var o = document.createElement('option');
          o.value = String(i); o.textContent = st.name; sel.appendChild(o);
        });
        sel.value = String(stateIdx);
        sel.onchange = function () { stateIdx = Number(sel.value); syncUi(); draw(); };
        ui.appendChild(sel);
      }
      var rng = document.createElement('input');
      rng.type = 'range'; rng.min = 0; rng.max = 100; rng.value = 0;
      rng.oninput = function () { pct = Number(rng.value) / 100; exploded = pct > 0; syncUi(); draw(); };
      ui.appendChild(rng);
      syncUi = function () {
        var st = states[stateIdx], empty = !st || !st.entries.length;
        rng.disabled = empty;
        rng.title = empty ? 'НЕТ ДАННЫХ по смещениям (CREOSON/pfc — identities)' : '';
        btn.classList.toggle('on', exploded);
      };
      syncUi();
      var vrow = document.createElement('div');
      ['iso', 'front', 'top', 'right'].forEach(function (v) {
        var b = document.createElement('button');
        b.textContent = { iso: 'Изометрия', front: 'Спереди', top: 'Сверху', right: 'Справа' }[v];
        b.onclick = function () { setView(v); };
        vrow.appendChild(b);
      });
      parent.appendChild(ui); parent.appendChild(vrow);
    }
    if (typeof document !== 'undefined' && canvas.parentNode) {
      var mrow = document.createElement('div');
      ['fill', 'wire', 'pts'].forEach(function (m) {
        var b2 = document.createElement('button');
        b2.type = 'button';
        b2.textContent = { fill: 'Заливка', wire: 'Сетка', pts: 'Точки' }[m];
        if (mode === m) b2.classList.add('on');
        b2.onclick = function () {
          mode = m; wire = m === 'wire';
          mrow.querySelectorAll('button').forEach(function (x) { x.classList.toggle('on', x === b2); });
          draw();
        };
        mrow.appendChild(b2);
      });
      canvas.parentNode.appendChild(mrow);
    }

    if (typeof ResizeObserver !== 'undefined' && canvas.parentNode) {
      new ResizeObserver(function () { draw(); }).observe(canvas.parentNode);
    }
    draw();
    return {
      redraw: draw,
      setWire: function (v) { wire = v; draw(); },
      setMode: function (m) { mode = m; wire = m === 'wire'; draw(); },
      setView: setView,
      setExplode: function (nameOrIdx, percent) {
        if (typeof nameOrIdx === 'number') stateIdx = nameOrIdx;
        else for (var i = 0; i < states.length; i++) if (states[i].name === nameOrIdx) { stateIdx = i; break; }
        if (percent !== undefined) pct = Math.max(0, Math.min(1, percent));
        exploded = true; syncUi(); draw();
      }
    };
  }

  function render2d(canvas, data, opts) {
    var ctx = canvas.getContext && canvas.getContext('2d');
    if (!ctx || !data || !data.verts || !data.verts.length) return null;
    var W = 0, H = 0;
    function fit() {
      var rect = canvas.getBoundingClientRect();
      var w = Math.round(rect.width * (window.devicePixelRatio || 1)), h = Math.round(rect.height * (window.devicePixelRatio || 1));
      if (w < 2 || h < 2) return false;
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      W = w; H = h;
      return true;
    }
    var mins = data.bbox.min, maxs = data.bbox.max;
    var c = [(mins[0] + maxs[0]) / 2, (mins[1] + maxs[1]) / 2, (mins[2] + maxs[2]) / 2];
    var span = Math.max(1e-6, maxs[0] - mins[0], maxs[1] - mins[1], maxs[2] - mins[2]);
      var zoom = opts.zoom || 1, rx = opts.rx === undefined ? -Math.PI / 2 : opts.rx,
        ry = opts.ry === undefined ? 15 * Math.PI / 180 : opts.ry;
    var colors = data.colors || [];
    function draw() {
      if (!fit()) {
        if (typeof requestAnimationFrame !== 'undefined') requestAnimationFrame(draw);
        return;
      }
      var sc = 0.42 * zoom * Math.min(W, H);
      ctx.fillStyle = opts.bg || '#eef2f6';
      ctx.fillRect(0, 0, W, H);
      var cx = Math.cos(rx), sx = Math.sin(rx), cy = Math.cos(ry), sy = Math.sin(ry);
      var nv = data.verts.map(function (v) {
        var x = (v[0] - c[0]) / span, y = (v[1] - c[1]) / span, z = (v[2] - c[2]) / span;
        var x1 = cy * x + sy * z, z1 = -sy * x + cy * z;
        var y2 = cx * y - sx * z1, z2 = sx * y + cx * z1;
        return [W / 2 + x1 * sc, H / 2 - y2 * sc, z2];
      });
      var faces = data.faces || [];
      var order = faces.map(function (f, i) {
        return [i, (nv[f[0]][2] + nv[f[1]][2] + nv[f[2]][2]) / 3];
      });
      order.sort(function (a, b) { return a[1] - b[1]; });          // художник: дальние раньше
      for (var k = 0; k < order.length; k++) {
        var f = faces[order[k][0]], a = nv[f[0]], b = nv[f[1]], d = nv[f[2]];
        var ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
        var vx = d[0] - a[0], vy = d[1] - a[1], vz = d[2] - a[2];
        var nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        var L = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
        var br = Math.max(0.30, Math.min(1.0, Math.abs((nx * 0.3 + ny * -0.5 + nz * 0.85) / L)));
        var cs = colors[order[k][0]], t = cs && cs[0] > 1 ? 1 / 255 : 1;
        var r0 = cs ? cs[0] * t : 0.30, g0 = cs ? cs[1] * t : 0.64, bl0 = cs ? cs[2] * t : 1.0;
        ctx.fillStyle = 'rgb(' + Math.round(r0 * br * 255) + ',' + Math.round(g0 * br * 255) +
                        ',' + Math.round(bl0 * br * 255) + ')';
        ctx.beginPath();
        ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.lineTo(d[0], d[1]);
        ctx.closePath(); ctx.fill();
      }
      ctx.strokeStyle = 'rgb(0, 0, 0)';
      var faces2 = data.faces || [], groups = data.groups || [];
      var st2 = [], dotn = [];
      for (var i2 = 0; i2 < faces2.length; i2++) {
        var f3 = faces2[i2];
        var p1 = nv[f3[0]], p2 = nv[f3[1]], p3 = nv[f3[2]];
        var u1 = [p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]];
        var v1 = [p3[0] - p1[0], p3[1] - p1[1], p3[2] - p1[2]];
        var n1 = [u1[1] * v1[2] - u1[2] * v1[1], u1[2] * v1[0] - u1[0] * v1[2], u1[0] * v1[1] - u1[1] * v1[0]];
        var L2 = Math.sqrt(n1[0] * n1[0] + n1[1] * n1[1] + n1[2] * n1[2]) || 1;
        n1 = [n1[0] / L2, n1[1] / L2, n1[2] / L2];
        var z1 = -sy * n1[0] + cy * n1[2];
        st2.push(-(sx * n1[1] + cx * z1));
        dotn.push(n1);
      }
      var map2 = {};
      for (var i3 = 0; i3 < faces2.length; i3++) {
        var f4 = faces2[i3];
        for (var k5 = 0; k5 < 3; k5++) {
          var e1 = f4[k5], e2 = f4[(k5 + 1) % 3];
          var key3 = e1 < e2 ? e1 + '_' + e2 : e2 + '_' + e1;
          if (map2[key3]) map2[key3].push(i3); else map2[key3] = [i3];
        }
      }
      var COS25 = Math.cos(25 * Math.PI / 180);
      function strokeSeg(a3, b3) {
        ctx.beginPath(); ctx.moveTo(nv[a3][0], nv[a3][1]); ctx.lineTo(nv[b3][0], nv[b3][1]); ctx.stroke();
      }
      Object.keys(map2).forEach(function (key4) {
        var fl = map2[key4], ok = false;
        if (fl.length === 1) ok = st2[fl[0]] > 0;
        else {
          var f5 = fl[0], f6 = fl[1];
          if (st2[f5] * st2[f6] < 0) ok = true;
          else if (st2[f5] < 0 && st2[f6] < 0) ok = false;
          else if (groups.length) ok = groups[f5] !== groups[f6];
          else {
            var dd = dotn[f5][0] * dotn[f6][0] + dotn[f5][1] * dotn[f6][1] + dotn[f5][2] * dotn[f6][2];
            ok = dd < COS25;
          }
        }
        if (!ok) return;
        var pr2 = key4.split('_');
        strokeSeg(Number(pr2[0]), Number(pr2[1]));
      });
      (data.lines || []).forEach(function (ln) {
        if (ln.length <= 2) return;
        ctx.beginPath();
        for (var i = 0; i < ln.length; i++) {
          if (i) ctx.lineTo(nv[ln[i]][0], nv[ln[i]][1]); else ctx.moveTo(nv[ln[i]][0], nv[ln[i]][1]);
        }
        ctx.stroke();
      });
    }
    if (typeof ResizeObserver !== 'undefined' && canvas.parentNode) {
      new ResizeObserver(function () { draw(); }).observe(canvas.parentNode);
    }
    draw();
    return { redraw: draw, setWire: function () { draw(); } };
  }

  global.MESH3D = { render: render, render2d: render2d, decode: decodeBlob };
})(typeof window !== 'undefined' ? window : globalThis);
