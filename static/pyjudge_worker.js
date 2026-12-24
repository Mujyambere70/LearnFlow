// A new opaque-origin worker receives only immutable runtime files and one exercise.
self.onmessage = async ({data}) => {
    self.onmessage = null;
    const {assets, source, tests} = data;
    const send = self.postMessage.bind(self);
    try {
        if(typeof source !== 'string' || source.length > 8000 || source.includes('\0')) throw Error('Invalid source');
        self.fetch = async path => {
            const name = String(path).split('/').pop();
            if (!Object.hasOwn(assets, name)) throw Error('Offline');
            return new Response(assets[name], {headers:{'Content-Type':
                name.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream'}});
        };
        const py = await loadPyodide({indexURL:'https://runtime.invalid/',stdout:()=>{},stderr:()=>{}});
        py.globals.set('submission_source',source);
        // Preserve Python float literals such as 2.0 across the JS boundary.
        py.globals.set('cases_json',tests);
        py.globals.set('stdio_mode', data.mode === 'stdio');
        send({type:'ready'});
        const start = performance.now();
        const results = py.runPython(`
import json, sys, io
from contextlib import contextmanager

@contextmanager
def input_stream(value):
    previous = sys.stdin
    try:
        sys.stdin = io.StringIO(value)
        yield
    finally:
        sys.stdin = previous

class Output(io.StringIO):
    def write(self, text):
        if self.tell() + len(text) > 4096:
            raise ValueError("Output exceeds 4096 characters")
        return super().write(text)

def equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(equal(a,b) for a,b in zip(actual,expected))
    return actual == expected

from contextlib import redirect_stdout, redirect_stderr
class Sink:
    def write(self, text):
        return len(text)
    def flush(self):
        pass
def check(source, cases):
    results = []
    program = compile(source, "<practice>", "exec")
    for args, expected in cases:
        scope = {"__name__":"practice"}
        try:
            output = Output() if stdio_mode else Sink()
            with input_stream(args[0] if stdio_mode else ""), redirect_stdout(output), redirect_stderr(Sink()):
                exec(program, scope)
                if stdio_mode:
                    scope["solve"]()
                    actual = output.getvalue()
                else:
                    actual = scope["solve"](*args)
                passed = equal(actual, expected)
                text = repr(actual)[:500]
        except BaseException as error:
            passed, text = False, (type(error).__name__ + ": " + str(error))[:500]
        results.append([bool(passed), text, repr(expected)[:500]])
    return json.dumps(results)
check(submission_source, json.loads(cases_json))
`);
        send({type:'done',results:JSON.parse(results),ms:Math.ceil(performance.now()-start)});
    } catch (error) { send({type:'error',message:String(error).slice(-600)}); }
};
