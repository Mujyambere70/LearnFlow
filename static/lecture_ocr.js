const editor = document.querySelector('#editor');
const notice = document.querySelector('#ocr-status');
const preview = document.querySelector('#preview');
const canvas = document.querySelector('#page');
const ctx = canvas.getContext('2d',{willReadFrequently:true});
const read = document.querySelector('#read');
const sources = document.querySelectorAll('#photo,#camera');
let vision, recognition;
const lightScan = document.querySelector('#light-scan');
const scanLanguage = document.querySelector('#scan-language');
const cancelScan = document.querySelector('#cancel-scan');
const undoScan = document.querySelector('#undo-scan');
const overflow = document.querySelector('#scan-overflow');
const extraText = overflow.querySelector('textarea');
const rotatePage = document.querySelector('#rotate-page');
document.querySelector('#save-overflow').onclick = () => {
    const link = document.createElement('a');
    link.download = 'LearnFlow-extra-text.txt';
    link.href = URL.createObjectURL(new Blob([extraText.value], {type:'text/plain;charset=utf-8'}));
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
};
rotatePage.onclick = () => {
    // Only copy the reduced preview, never the full camera image.
    const copy = document.createElement('canvas');
    copy.width = canvas.width;
    copy.height = canvas.height;
    copy.getContext('2d').drawImage(canvas,0,0);
    canvas.width = copy.height;
    canvas.height = copy.width;
    ctx.save();
    ctx.translate(canvas.width,0);
    ctx.rotate(Math.PI/2);
    ctx.drawImage(copy,0,0);
    ctx.restore();
    copy.width = copy.height = 0;
};
const testScan = document.querySelector('#scan-test');
const reduced = navigator.connection?.saveData || (navigator.deviceMemory && navigator.deviceMemory <= 2);
if (reduced) {
    lightScan.checked = true;
    scanLanguage.value = document.documentElement.lang === 'ru' ? 'rus' : 'eng';
}
let previousText = '';
editor.form.addEventListener('input', () => { undoScan.hidden = true; previousText = ''; });
undoScan.onclick = () => {
    editor.value = previousText;
    editor.dispatchEvent(new Event('input', {bubbles:true}));
    notice.textContent = '';
    editor.focus();
};
const dictate = document.querySelector('#dictate');
const locale = document.querySelector('#voice');

function appendText(text) {
    if (!text.trim()) { notice.textContent = notice.dataset.error; return; }
    const value = editor.value + (editor.value ? '\n' : '') + text.trim();
    if (value.length > editor.maxLength) {
        extraText.value += (extraText.value ? '\n' : '') + text.trim();
        overflow.hidden = false;
        notice.textContent = overflow.querySelector('label').textContent.trim();
        recognition?.stop();
        return;
    }
    const before = editor.value;
    editor.value = value;
    editor.dispatchEvent(new Event('input', {bubbles:true}));
    previousText = before;
    undoScan.hidden = false;
    notice.textContent = notice.dataset.ok;
}
function resetImage() {
    canvas.width = canvas.height = 0;
    preview.hidden = true;
    sources.forEach(input => input.value = '');
}
document.querySelector('#clear').onclick = resetImage;
function enhance(image) {
    return new Promise((resolve,reject) => {
        vision = new Worker('/static/vendor/lecture_worker.js');
        const timer = setTimeout(reject,45000);
        cancelScan.hidden = false;
        cancelScan.onclick = () => {
            clearTimeout(timer);
            vision.terminate();
            reject(new DOMException('Scan cancelled','AbortError'));
        };
        vision.onmessage = ({data}) => {
            clearTimeout(timer);
            if (data.error) reject();
            else resolve(data);
        };
        vision.onerror = (e) => { console.error(e.message);clearTimeout(timer); reject();};
        vision.postMessage(image,[image.data.buffer]);
    });
}

// Ask the decoder for a small bitmap before allocating the preview canvas.
// Read only the header. Other formats still use the browser's normal decoder.
async function previewBitmap(file, size) {
    const data = new DataView(await file.slice(0,131072).arrayBuffer());
    let width, height;
    if (file.type === 'image/png' && data.byteLength >= 24 && data.getUint32(0) === 0x89504e47) {
        width = data.getUint32(16);
        height = data.getUint32(20);
    } else if (file.type === 'image/jpeg' && data.byteLength >= 12 && data.getUint16(0) === 0xffd8) {
        for (let i=2; i+9<data.byteLength && data.getUint8(i)===255;) {
            const tag = data.getUint8(i+1);
            if ([192,193,194].includes(tag)) {
                height = data.getUint16(i+5);
                width = data.getUint16(i+7);
                break;
            }
            const length = data.getUint16(i+2);
            if (length<2 || tag===218) break;
            i+=length+2;
        }
    }
    if (width && height && Math.max(width,height)>size) {
        if (width*height>64000000) throw new Error();
        // One dimension preserves the browser's orientation and aspect ratio.
        const edge = Math.max(1,Math.ceil(size*Math.min(width,height)/Math.max(width,height)));
        const bounds = height>width ? {resizeWidth:edge} : {resizeHeight:edge};
        return createImageBitmap(file,bounds);
    }
    return createImageBitmap(file);
}

for (const input of sources) {
    input.onchange = async () => {
        const file = input.files[0];
        if (!file) return;
        resetImage();
        notice.textContent = notice.dataset.busy;
        testScan.disabled = lightScan.disabled = true;
        sources.forEach(el => el.disabled = true);
        let bitmap;
        try {
            if (file.size > 12000000 || !['image/png','image/jpeg','image/webp'].includes(file.type)) throw new Error();
            const size = lightScan.checked ? 1280 : 2000;
            bitmap = await previewBitmap(file,size);
            const scale = Math.min(1,size/Math.max(bitmap.width,bitmap.height));
            canvas.width = Math.max(1,Math.round(bitmap.width*scale));
            canvas.height = Math.max(1,Math.round(bitmap.height*scale));
            ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
            bitmap.close();
            bitmap = null;
            canvas.dataset.cropped = 'false';
            notice.textContent = '';
            if (!lightScan.checked) {
                notice.textContent = notice.dataset.busy;
                try {
                    const page = await enhance(ctx.getImageData(0,0,canvas.width,canvas.height));
                    const pixels = new ImageData(page.pixels,page.w,page.h);
                    canvas.width = page.w;
                    canvas.height = page.h;
                    canvas.dataset.cropped = String(page.cropped);
                    ctx.putImageData(pixels,0,0);
                    notice.textContent = '';
                } catch (error) {
                    if (error?.name === 'AbortError') {
                        resetImage();
                        notice.textContent = '';
                        return;
                    }
                    // Cropping is optional. The original preview is still useful.
                    notice.textContent = notice.dataset.plain;
                }
            }
            preview.hidden = false;
        } catch { notice.textContent = notice.dataset.error; }
        finally {
            vision?.terminate();
            vision = null;
            cancelScan.hidden = true;
            cancelScan.onclick = null;
            bitmap?.close();
            testScan.disabled = lightScan.disabled = false;
            sources.forEach(el => el.disabled = false);
        }
    };
}

read.onclick = () => recognizePage(false);
testScan.onclick = () => recognizePage(true);
async function recognizePage(sample) {
    const start = performance.now();
    const source = sample ? document.createElement('canvas') : canvas;
    if (sample) {
        source.width = 1200;
        source.height = 400;
        const drawing = source.getContext('2d');
        drawing.fillStyle = 'white';
        drawing.fillRect(0,0,1200,400);
        drawing.fillStyle = 'black';
        drawing.font = 'bold 120px sans-serif';
        drawing.fillText('12345 67890',130,235);
    }
    notice.textContent = notice.dataset.busy;
    const controls = [...sources,testScan,read,rotatePage,scanLanguage,document.querySelector('#clear')];
    controls.forEach(el => el.disabled = true);
    cancelScan.hidden = false;
    let worker, finished = false, stopped = false, timer;
    const interrupt = new Promise((resolve,reject) => {
        timer = setTimeout(reject,90000);
        cancelScan.onclick = () => { stopped = true; reject(); };
    });
    async function recognize() {
        const path = '/static/vendor/tess/';
        if (!window.Tesseract) await new Promise((resolve,reject) => {
            const script = document.createElement('script');
            Object.assign(script,{src:path+'tesseract.min.js',onload:resolve,onerror:reject});
            document.head.append(script);
        });
        if (finished) return;
        worker = await Tesseract.createWorker(scanLanguage.value,1,{
            workerPath:path+'worker.min.js',workerBlobURL:false,corePath:path+'core',
            langPath:path+'lang',gzip:true,cacheMethod:'none'
        });
        // Creation can finish after a timeout or cancellation.
        if (finished) { worker.terminate(); return; }
        await worker.setParameters({tessedit_pageseg_mode:'6'});
        if (!finished) return (await worker.recognize(source)).data.text;
    }
    try {
        const text = await Promise.race([recognize(),interrupt]);
        if (sample) {
            const result = text.replace(/\s/g,'') === '1234567890' ? testScan.dataset.pass : testScan.dataset.fail;
            notice.textContent = result + ' · ' + Math.round(performance.now()-start) + ' ms';
        } else appendText(text);
    } catch { notice.textContent = stopped ? '' : notice.dataset.error; }
    finally {
        finished = true;
        clearTimeout(timer);
        cancelScan.hidden = true;
        cancelScan.onclick = null;
        worker?.terminate();
        if (sample) source.width = source.height = 0;
        controls.forEach(el => el.disabled = false);
    }
};

const install = document.querySelector('#install-voice');
locale.onchange = () => { install.hidden = true; notice.textContent = ''; };
install.onclick = async () => {
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    install.disabled = locale.disabled = dictate.disabled = true;
    notice.textContent = install.textContent + '…';
    try {
        const ready = await Speech.install({langs:[locale.value], processLocally:true});
        install.hidden = ready;
        notice.textContent = ready ? install.dataset.ready : notice.dataset.local;
    } catch { notice.textContent = notice.dataset.local; }
    finally { install.disabled = locale.disabled = dictate.disabled = false; }
};

dictate.onclick = async () => {
    if (recognition) { recognition.stop(); return; }
    const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
    try {
        dictate.disabled = locale.disabled = true;
        const engine = new Speech();
        // Cloud-backed implementations are deliberately excluded.
        if (!('processLocally' in engine)) throw new Error();
        engine.processLocally = true;
        if (!engine.processLocally) throw new Error();
        if (Speech.available && Speech.install) {
            const state = await Speech.available({langs:[locale.value], processLocally:true});
            install.hidden = state !== 'downloadable';
            if (state !== 'available') {
                notice.textContent = notice.dataset.local;
                return;
            }
        }
        engine.continuous = true;
        engine.lang = locale.value;
        engine.onresult = event => {
            for (let i=event.resultIndex;i<event.results.length;i++) {
                if (event.results[i].isFinal) appendText(event.results[i][0].transcript);
            }
        };
        engine.onerror = () => { notice.textContent = notice.dataset.local; };
        engine.onend = () => { recognition=null; locale.disabled=false; dictate.textContent=dictate.dataset.start; };
        engine.start();
        recognition = engine;
        dictate.textContent = dictate.dataset.stop;
        notice.textContent = '';
    } catch { notice.textContent = notice.dataset.local; }
    finally { dictate.disabled = false; locale.disabled = Boolean(recognition); }
};
document.addEventListener('visibilitychange',() => { if (document.hidden) recognition?.abort(); });
window.addEventListener('pagehide',() => {
    recognition?.abort();
    vision?.terminate();
    cancelScan.onclick?.();
    resetImage();
});
