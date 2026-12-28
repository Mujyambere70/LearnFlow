import {pipeline, env} from './speech-v1/transformers.min.js';

env.allowLocalModels = true;
env.allowRemoteModels = false;
env.localModelPath = '/static/speech-v1/';
env.backends.onnx.wasm.wasmPaths = new URL('./speech-v1/', self.location).href;
env.backends.onnx.wasm.numThreads = 1;

self.onmessage = async ({data: {samples, language}}) => {
    try {
        const recognize = await pipeline('automatic-speech-recognition', 'whisper', {
            dtype: 'q8', device: 'wasm'
        });
        self.postMessage({stage: 'ready'});
        // Bound each inference call and send usable progress before the next section.
        const rate = 16000, batch = 90 * rate;
        for (let i = 0; i < samples.length; i += batch) {
            const end = Math.min(samples.length, i + batch);
            const result = await recognize(samples.subarray(i, end), {
                language, task: 'transcribe', chunk_length_s: 25, stride_length_s: 4,
                return_timestamps: true
            });
            self.postMessage({chunks: result.chunks, offset: i / rate, end: end / rate,
                progress: Math.floor(end * 100 / samples.length), done: end === samples.length});
        }
    } catch {
        self.postMessage({error: true});
    }
};
