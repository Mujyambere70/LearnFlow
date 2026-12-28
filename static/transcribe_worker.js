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
        const result = await recognize(samples, {
            language, task: 'transcribe', chunk_length_s: 25, stride_length_s: 4,
            return_timestamps: true
        });
        self.postMessage({chunks: result.chunks});
    } catch (error) {
        self.postMessage({error: error.message});
    }
};
