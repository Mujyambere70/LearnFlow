const editor = document.querySelector('#editor');
const notice = document.querySelector('#ocr-status');
const preview = document.querySelector('#preview');
const canvas = document.querySelector('#page');
const ctx = canvas.getContext('2d',{willReadFrequently:true});
const read = document.querySelector('#read');
const sources = document.querySelectorAll('#photo,#camera');
let vision, ocr, recognition;
const dictate = document.querySelector('#dictate');
const locale = document.querySelector('#voice');

function appendText(text) {
    if (!text.trim()) { notice.textContent = notice.dataset.error; return; }
    editor.value += (editor.value ? '\n' : '') + text.trim();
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
        vision.onmessage = ({data}) => {
            clearTimeout(timer);
            if (data.error) reject();
            else resolve(data);
        };
        vision.onerror = (e) => { console.error(e.message);clearTimeout(timer); reject();};
        vision.postMessage(image,[image.data.buffer]);
    });
}

for (const input of sources) {
    input.onchange = async () => {
        const file = input.files[0];
        if (!file) return;
        resetImage();
        notice.textContent = notice.dataset.busy;
        sources.forEach(el => el.disabled = true);
        let bitmap;
        try {
            if (file.size > 12000000 || !['image/png','image/jpeg','image/webp'].includes(file.type)) throw new Error();
            bitmap = await createImageBitmap(file);
            const scale = Math.min(1,2000/Math.max(bitmap.width,bitmap.height));
            canvas.width = Math.round(bitmap.width*scale);
            canvas.height = Math.round(bitmap.height*scale);
            ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
            const page = await enhance(ctx.getImageData(0,0,canvas.width,canvas.height));
            canvas.width = page.w;
            canvas.height = page.h;
            canvas.dataset.cropped = String(page.cropped);
            ctx.putImageData(new ImageData(page.pixels,page.w,page.h),0,0);
            preview.hidden = false;
            notice.textContent = '';
        } catch { notice.textContent = notice.dataset.error; }
        finally {
            vision?.terminate();
            bitmap?.close();
            sources.forEach(el => el.disabled = false);
        }
    };
}

read.onclick = async () => {
    notice.textContent = notice.dataset.busy;
    const controls = [...sources,read,document.querySelector('#clear')];
    controls.forEach(el => el.disabled = true);
    try {
        const path = '/static/vendor/tess/';
        if (!window.Tesseract) await new Promise((resolve,reject) => {
            const script = document.createElement('script');
            Object.assign(script,{src:path+'tesseract.min.js',onload:resolve,onerror:reject});
            document.head.append(script);
        });
        ocr = await Tesseract.createWorker('eng+rus',1,{
            workerPath:path+'worker.min.js',workerBlobURL:false,corePath:path+'core',
            langPath:path+'lang',gzip:true,cacheMethod:'none'
        });
        await ocr.setParameters({tessedit_pageseg_mode:'6'});
        appendText((await ocr.recognize(canvas)).data.text);
    } catch { notice.textContent = notice.dataset.error; }
    finally {
        ocr?.terminate();
        ocr = null;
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
    ocr?.terminate();
    resetImage();
});
