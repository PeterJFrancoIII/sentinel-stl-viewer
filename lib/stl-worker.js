// Offloads STL parsing and mesh inspection from the UI thread.
import initWasm from './wasm/sentinel_stl.js';

let module = null;
let modulePromise = null;

async function getModule() {
  if (!modulePromise) {
    modulePromise = initWasm().then((instance) => { module = instance; return instance; });
  }
  return modulePromise;
}

function copyBuffer(pointer, count) {
  if (!pointer || !count) return new Float32Array();
  return new Float32Array(module.HEAPU8.buffer, pointer, count).slice();
}

let workQueue = Promise.resolve();

self.onmessage = (event) => {
  // The C++ bridge has one result slot; serialize jobs to keep that slot safe.
  workQueue = workQueue.then(() => inspect(event.data));
};

async function inspect({ id, name, buffer }) {
  try {
    const wasm = await getModule();
    module = wasm;
    const input = wasm._sentinel_alloc(buffer.byteLength);
    if (!input) throw new Error('Could not allocate WASM input memory');
    try {
      wasm.HEAPU8.set(new Uint8Array(buffer), input);
      const encodedName = new TextEncoder().encode(name);
      const namePointer = wasm._malloc(encodedName.length + 1);
      let report = '';
      try {
        if (!namePointer) throw new Error('Could not allocate WASM filename memory');
        wasm.HEAPU8.set(encodedName, namePointer);
        wasm.HEAPU8[namePointer + encodedName.length] = 0;
        report = wasm.UTF8ToString(wasm._sentinel_inspect(input, buffer.byteLength, namePointer));
      } finally {
        if (namePointer) wasm._free(namePointer);
        wasm._free(input);
      }
      if (!report) throw new Error(wasm.UTF8ToString(wasm._sentinel_error()) || 'Could not parse STL');

      const metrics = wasm.UTF8ToString(wasm._sentinel_metrics_json());
      const positions = copyBuffer(wasm._sentinel_position_data(), wasm._sentinel_position_count());
      const normals = copyBuffer(wasm._sentinel_normal_data(), wasm._sentinel_normal_count());
      const hasNormals = wasm._sentinel_has_normals() === 1;
      self.postMessage({
        id, report: JSON.parse(report), metrics: JSON.parse(metrics),
        positions, normals, hasNormals,
      }, [positions.buffer, normals.buffer]);
      wasm._sentinel_clear_result();
    } catch (error) {
      wasm._sentinel_clear_result();
      throw error;
    }
  } catch (error) {
    self.postMessage({ id, error: error.message || String(error) });
  }
}
