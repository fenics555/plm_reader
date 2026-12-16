/* widget3d.js — V247: минимальный WebGL-вьювер .s3d для карточки `/plm/` и виджета
 * WordPress. Один код на обе среды: `MESH3D.render(canvas, data)`.
 * data: {verts:[[x,y,z],…], faces:[[i,j,k],…], lines:[[i,…],…], bbox:{min,max}}.
 * Мышь: тянуть = вращение, колесо = зум, двойной клик = сброс. wire=true — сетка.
 * Никаких внешних библиотек.
 */
(function (global) {
  'use strict';

  function render(canvas, data, opts) {
    opts = opts || {};
    var gl = canvas.getContext && canvas.getContext('webgl');
    if (!gl || !data || !data.verts || !data.verts.length) {
      var p = canvas.parentNode;
      if (p) p.textContent = '3D недоступно: ' + (data && data.error ? data.error : 'нет WebGL или нет сетки');
      return null;
    }
    var W = canvas.width, H = canvas.height;
    var mins = data.bbox.min, maxs = data.bbox.max;
    var c = [(mins[0] + maxs[0]) / 2, (mins[1] + maxs[1]) / 2, (mins[2] + maxs[2]) / 2];
    var span = Math.max(1e-6, maxs[0] - mins[0], maxs[1] - mins[1], maxs[2] - mins[2]);
    var zoom = 1, rx = -0.5, ry = 0.6, wire = !!opts.wire;

    var vs = 'attribute vec3 p; attribute vec3 col;' +
      'varying vec3 vcol; uniform float zoom, rx, ry, sc;' +
      'void main(){ float cx=cos(rx),sx=sin(rx),cy=cos(ry),sy=sin(ry);' +
      'vec3 q=p; q=mat3(cy,0.,sy, 0.,1.,0., -sy,0.,cy)*q;' +
      'q=mat3(1.,0.,0., 0.,cx,-sx, 0.,sx,cx)*q;' +
      'gl_Position=vec4(q*zoom*sc,1.0); vcol=col; }';
    var fs = 'precision mediump float; varying vec3 vcol; void main(){ gl_FragColor=vec4(vcol,1.0); }';
    function sh(t, src) {
      var s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s); return s;
    }
    var prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, vs));
    gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(prog); gl.useProgram(prog);
    var uZoom = gl.getUniformLocation(prog, 'zoom'),
        uRx = gl.getUniformLocation(prog, 'rx'),
        uRy = gl.getUniformLocation(prog, 'ry'),
        uSc = gl.getUniformLocation(prog, 'sc');
    var aP = gl.getAttribLocation(prog, 'p'), aC = gl.getAttribLocation(prog, 'col');
    gl.enableVertexAttribArray(aP); gl.enableVertexAttribArray(aC);
    gl.clearColor(0.055, 0.072, 0.101, 1.0);
    gl.enable(gl.DEPTH_TEST);

    var nv = data.verts.map(function (v) {
      return [(v[0] - c[0]) / span, (v[1] - c[1]) / span, (v[2] - c[2]) / span];
    });

    function draw() {
      gl.viewport(0, 0, W, H);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform1f(uZoom, zoom); gl.uniform1f(uRx, rx); gl.uniform1f(uRy, ry);
      gl.uniform1f(uSc, 0.42);

      var faces = data.faces || [], lines = data.lines || [];
      var nF = faces.length, pts = 0;
      var facePts = wire ? nF * 6 : nF * 3;
      var linePts = 0;
      lines.forEach(function (ln) { linePts += ln.length; });
      var total = facePts + linePts;
      if (!total) return;

      var buf = new Float32Array(total * 6);               // pos3 + col3 на точку
      var o = 0;
      function put(i, r, g, b) {
        buf[o++] = nv[i][0]; buf[o++] = nv[i][1]; buf[o++] = nv[i][2];
        buf[o++] = r; buf[o++] = g; buf[o++] = b;
      }
      function light(nx, ny, nz) {
        var d = nx * 0.3 + ny * -0.5 + nz * 0.85;
        return Math.max(0.12, Math.abs(d));
      }
      for (var f = 0; f < nF; f++) {
        var t = faces[f], a = t[0], b = t[1], d = t[2];
        var ax = nv[b][0] - nv[a][0], ay = nv[b][1] - nv[a][1], az = nv[b][2] - nv[a][2];
        var bx = nv[d][0] - nv[a][0], by = nv[d][1] - nv[a][1], bz = nv[d][2] - nv[a][2];
        var nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx;
        var L = Math.sqrt(nx * nx + ny * ny + nz * nz) || 1;
        var br = light(nx / L, ny / L, nz / L);
        var r = 0.30 * br, g = 0.64 * br, bl = 1.0 * br;
        if (!wire) {
          put(a, r, g, bl); put(b, r, g, bl); put(d, r, g, bl);
        } else {
          put(a, r, g, bl); put(b, r, g, bl); put(b, r, g, bl);
          put(d, r, g, bl); put(d, r, g, bl); put(a, r, g, bl);
        }
      }
      lines.forEach(function (ln) {
        for (var k = 0; k < ln.length; k++) put(ln[k], 0.98, 0.65, 0.25);
      });

      gl.bufferData(gl.ARRAY_BUFFER, buf, gl.DYNAMIC_DRAW);
      gl.vertexAttribPointer(aP, 3, gl.FLOAT, false, 24, 0);
      gl.vertexAttribPointer(aC, 3, gl.FLOAT, false, 24, 12);
      if (nF) gl.drawArrays(wire ? gl.LINES : gl.TRIANGLES, 0, facePts);
      if (linePts) gl.drawArrays(gl.LINE_STRIP, facePts, linePts);
    }

    canvas.onmousedown = function (e) {
      var px = e.clientX, py = e.clientY, down = true;
      canvas.onmousemove = function (e2) {
        if (!down) return;
        ry += (e2.clientX - px) * 0.01; rx += (e2.clientY - py) * 0.01;
        px = e2.clientX; py = e2.clientY; draw();
      };
      canvas.onmouseup = function () { canvas.onmousemove = null; down = false; };
    };
    canvas.onwheel = function (e) {
      zoom = Math.max(0.2, Math.min(6, zoom * (e.deltaY < 0 ? 1.12 : 0.9))); draw();
    };
    canvas.ondblclick = function () { rx = -0.5; ry = 0.6; zoom = 1; draw(); };
    draw();
    return { redraw: draw, setWire: function (v) { wire = v; draw(); } };
  }

  global.MESH3D = { render: render };
})(typeof window !== 'undefined' ? window : globalThis);
