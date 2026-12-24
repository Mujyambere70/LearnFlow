'use strict';
importScripts('/static/vendor/opencv.js');

// Find the largest paper-like quadrilateral, ignoring noise and tiny diagrams.
function corners(edges, keep) {
    const contours = keep(new cv.MatVector());
    const tree = keep(new cv.Mat());
    cv.findContours(edges, contours, tree, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE);
    let largest = edges.rows * edges.cols * 0.24;
    let best;
    const poly = keep(new cv.Mat());
    for (let i=0; i<contours.size(); i++) {
        const contour = contours.get(i);
        try {
            const size = cv.contourArea(contour);
            if (size <= largest) continue;
            cv.approxPolyDP(contour, poly, cv.arcLength(contour, true)*0.02, true);
            if (poly.rows !== 4 || !cv.isContourConvex(poly)) continue;
            const points = Array.from({length:4}, (_,n) => Array.from(poly.data32S.slice(n*2,n*2+2)));
            points.sort((a,b) => a[1]-b[1]);
            const byX = (a,b) => a[0]-b[0];
            const [tl,tr] = points.slice(0,2).sort(byX);
            const [bl,br] = points.slice(2).sort(byX);
            best = [tl,tr,br,bl];
            largest = size;
        } finally { contour.delete(); }
    }
    return best;
}

self.onmessage = async ({data}) => {
    const mats = [];
    const keep = mat => { mats.push(mat); return mat; };
    try {
        if (!cv.Mat) await new Promise(resolve => { cv.onRuntimeInitialized = () => resolve(); });
        const input = keep(cv.matFromImageData(data));
        let gray = keep(new cv.Mat());
        const edges = keep(new cv.Mat());
        cv.cvtColor(input, gray, cv.COLOR_RGBA2GRAY);
        cv.GaussianBlur(gray, edges, new cv.Size(5,5), 0);
        cv.Canny(edges, edges, 45, 130);
        const box = corners(edges, keep);
        if (box) {
            const [tl,tr,br,bl] = box;
            const dist = (a,b) => Math.round(Math.hypot(a[0]-b[0], a[1]-b[1]));
            const w = Math.max(dist(tl,tr),dist(bl,br));
            const h = Math.max(dist(tl,bl),dist(tr,br));
            const src = keep(cv.matFromArray(4,1,cv.CV_32FC2,box.flat()));
            const dst = keep(cv.matFromArray(4,1,cv.CV_32FC2,[0,0,w-1,0,w-1,h-1,0,h-1]));
            const transform = keep(cv.getPerspectiveTransform(src,dst));
            const page = keep(new cv.Mat());
            cv.warpPerspective(gray,page,transform,new cv.Size(w,h));
            const pad = Math.floor(Math.min(w,h)*0.012);
            gray = keep(page.roi(new cv.Rect(pad,pad,w-2*pad,h-2*pad)));
        }
        const ink = keep(new cv.Mat());
        cv.adaptiveThreshold(gray,ink,255,cv.ADAPTIVE_THRESH_GAUSSIAN_C,cv.THRESH_BINARY,41,12);
        const out = keep(new cv.Mat());
        cv.cvtColor(ink,out,cv.COLOR_GRAY2RGBA);
        const pixels = new Uint8ClampedArray(out.data);
        self.postMessage({pixels,w:out.cols,h:out.rows,cropped:Boolean(box)},[pixels.buffer]);
    } catch (e) { console.error(String(e).slice(0,200)); self.postMessage({error:true}); }
    finally { while (mats.length) mats.pop().delete(); }
};
