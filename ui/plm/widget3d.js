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
      var p2d = render2d(canvas, data, opts);
      if (p2d) return p2d;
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
      'varying vec3 vcol; uniform float zoom, rx, ry, sc, bias;' +
      'void main(){ float cx=cos(rx),sx=sin(rx),cy=cos(ry),sy=sin(ry);' +
      'vec3 q=p; q=mat3(cy,0.,sy, 0.,1.,0., -sy,0.,cy)*q;' +
      'q=mat3(1.,0.,0., 0.,cx,-sx, 0.,sx,cx)*q;' +
      'gl_Position=vec4(q.x*zoom*sc, q.y*zoom*sc, q.z*zoom*sc*0.25-bias,1.0); vcol=col; }';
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
        uSc = gl.getUniformLocation(prog, 'sc'),
        uBias = gl.getUniformLocation(prog, 'bias');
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

    var nv = data.verts.map(function (v) {
      return [(v[0] - c[0]) / span, (v[1] - c[1]) / span, (v[2] - c[2]) / span];
    });

    function draw() {
      gl.viewport(0, 0, W, H);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.uniform1f(uZoom, zoom); gl.uniform1f(uRx, rx); gl.uniform1f(uRy, ry);
      gl.uniform1f(uSc, 0.42);

      var faces = data.faces || [], lines = data.lines || [], groups = data.groups || [];
      var nF = faces.length;
      var cy = Math.cos(ry), sy = Math.sin(ry), cx = Math.cos(rx), sx = Math.sin(rx);
      function rot(n) {
        var x1 = cy * n[0] + sy * n[2], y1 = n[1], z1 = -sy * n[0] + cy * n[2];
        return [x1, cx * y1 - sx * z1, sx * y1 + cx * z1];
      }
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

  function render2d(canvas, data, opts) {
    var ctx = canvas.getContext && canvas.getContext('2d');
    if (!ctx || !data || !data.verts || !data.verts.length) return null;
    var W = canvas.width, H = canvas.height;
    var mins = data.bbox.min, maxs = data.bbox.max;
    var c = [(mins[0] + maxs[0]) / 2, (mins[1] + maxs[1]) / 2, (mins[2] + maxs[2]) / 2];
    var span = Math.max(1e-6, maxs[0] - mins[0], maxs[1] - mins[1], maxs[2] - mins[2]);
    var zoom = opts.zoom || 1, rx = opts.rx === undefined ? -0.5 : opts.rx,
        ry = opts.ry === undefined ? 0.6 : opts.ry, sc = 0.42 * zoom * Math.min(W, H);
    var colors = data.colors || [];
    function draw() {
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
    draw();
    return { redraw: draw, setWire: function () { draw(); } };
  }

  global.MESH3D = { render: render, render2d: render2d };
})(typeof window !== 'undefined' ? window : globalThis);
