import {pipeline, env} from './speech-v1/transformers.min.js';

env.allowLocalModels = true;
env.allowRemoteModels = false;
env.localModelPath = '/static/speech-v1/';
env.backends.onnx.wasm.wasmPaths = new URL('./speech-v1/', self.location).href;
env.backends.onnx.wasm.numThreads = 1;

let recognize;
self.onmessage = async ({data: {samples, language, offset, end}}) => {
    try {
        // Avoid invented captions during silent exercises. Keep quiet speech
        // and a little padding at each edge, preserving the video timeline.
        const rate = 16000;
        const audible = value => Math.abs(value) > 0.000016;
        const first = samples.findIndex(audible);
        if (first === -1) {
            self.postMessage({chunks: [], offset, end});
            return;
        }
        let last = samples.length - 1;
        while (!audible(samples[last])) last--;
        const start = Math.max(0, first - rate / 2);
        samples = samples.subarray(start, last + 1 + rate / 2);
        offset += start / rate;
        end = Math.min(end, offset + samples.length / rate);
        if (!recognize) {
            recognize = await pipeline('automatic-speech-recognition', 'whisper', {
                dtype: 'q8', device: 'wasm'
            });
            self.postMessage({stage: 'ready'});
        }
        const result = await recognize(samples, {
            language, task: 'transcribe', chunk_length_s: 25, stride_length_s: 4,
            return_timestamps: true
        });
        self.postMessage({chunks:result.chunks, offset, end});
    } catch {
        self.postMessage({error:true});
    }
};
