// Tao ma QR (version 3, muc sua loi L, mask 0) dang SVG. Toi da 53 byte, du cho qrToken.
function qrSvg(text, px = 132) {
  const N = 29, DATA = 55, EC = 15;
  const bytes = [...new TextEncoder().encode(text)];
  if (bytes.length > 53) return '';
  // Du lieu: mode byte (0100) + do dai 8 bit + noi dung + dem
  let bits = '0100' + bytes.length.toString(2).padStart(8, '0') + bytes.map(b => b.toString(2).padStart(8, '0')).join('') + '0000';
  bits = bits.slice(0, DATA * 8);
  while (bits.length % 8) bits += '0';
  const data = bits.match(/.{8}/g).map(b => parseInt(b, 2));
  for (let i = 0; data.length < DATA; i++) data.push(i % 2 ? 0x11 : 0xEC);
  // Reed-Solomon tren GF(256)
  const exp = [], log = [];
  for (let i = 0, x = 1; i < 255; i++) { exp[i] = x; log[x] = i; x <<= 1; if (x & 256) x ^= 0x11D; }
  const mul = (a, b) => a && b ? exp[(log[a] + log[b]) % 255] : 0;
  let gen = [1];
  for (let i = 0; i < EC; i++) {
    const next = Array(gen.length + 1).fill(0);
    gen.forEach((g, j) => { next[j] ^= g; next[j + 1] ^= mul(g, exp[i]); });
    gen = next;
  }
  const rem = [...data, ...Array(EC).fill(0)];
  for (let i = 0; i < DATA; i++) { const f = rem[i]; gen.forEach((g, j) => rem[i + j] ^= mul(g, f)); }
  const stream = [...data, ...rem.slice(DATA)].map(b => b.toString(2).padStart(8, '0')).join('');
  // Ma tran: null = o trong cho du lieu
  const m = Array.from({ length: N }, () => Array(N).fill(null));
  const square = (r, c, size, fn) => {
    for (let i = 0; i < size; i++) for (let j = 0; j < size; j++)
      if (m[r + i] && m[r + i][c + j] !== undefined) m[r + i][c + j] = fn(i, j);
  };
  for (const [r, c] of [[-1, -1], [-1, N - 8], [N - 8, -1]])
    square(r, c, 9, (i, j) => { const d = Math.max(Math.abs(i - 4), Math.abs(j - 4)); return d !== 2 && d !== 4 ? 1 : 0; });
  square(20, 20, 5, (i, j) => Math.max(Math.abs(i - 2), Math.abs(j - 2)) === 1 ? 0 : 1);
  for (let i = 8; i < N - 8; i++) m[6][i] = m[i][6] = i % 2 ? 0 : 1;
  const fmt = [...'111011111000100'].map(Number);
  for (let i = 0; i < 15; i++) {
    const a = i < 6 ? [8, i] : i < 8 ? [8, i + 1] : i === 8 ? [7, 8] : [14 - i, 8];
    const b = i < 7 ? [N - 1 - i, 8] : [8, N - 15 + i];
    m[a[0]][a[1]] = m[b[0]][b[1]] = fmt[i];
  }
  m[N - 8][8] = 1;
  let k = 0, up = true;
  for (let c = N - 1; c > 0; c -= 2, up = !up) {
    if (c === 6) c--;
    for (let i = 0; i < N; i++) for (const x of [c, c - 1]) {
      const r = up ? N - 1 - i : i;
      if (m[r][x] === null) m[r][x] = Number(stream[k++] || 0) ^ ((r + x) % 2 ? 0 : 1);
    }
  }
  let path = '';
  m.forEach((row, r) => row.forEach((v, c) => { if (v) path += `M${c + 4} ${r + 4}h1v1h-1z`; }));
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${px}" height="${px}" viewBox="0 0 ${N + 8} ${N + 8}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/><path d="${path}"/></svg>`;
}
