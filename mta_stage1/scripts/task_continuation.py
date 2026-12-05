"""Serializable continuations for the simulator's trusted task programs.

Python generator frames cannot be saved. Compile their restricted control flow
once into explicit instruction/locals state, preserving the existing train logic.
Restoration loads that state; it executes no past tasks or simulation actions.
Only repository-owned Python is accepted, never scenario/user-supplied code.
"""
import ast
import importlib
import inspect
import textwrap
from functools import lru_cache


@lru_cache(maxsize=256)
def instructions(source):
    function=ast.parse(source).body[0]
    if not isinstance(function,(ast.FunctionDef,ast.AsyncFunctionDef)):raise ValueError('Expected task function')
    ops=[];counter=0
    def emit(*op):ops.append(op);return len(ops)-1
    def block(statements,loop=None):
        nonlocal counter
        for s in statements:
            if isinstance(s,ast.If):
                branch=emit('test',ast.unparse(s.test),None)
                block(s.body,loop);jump=emit('jump',None)
                ops[branch]=('test',ast.unparse(s.test),len(ops));block(s.orelse,loop)
                ops[jump]=('jump',len(ops))
            elif isinstance(s,ast.For):
                key=f'__continuation_iterator_{counter}';counter+=1
                emit('iterate',key,ast.unparse(s.iter));top=len(ops)
                advance=emit('next',key,ast.unparse(s.target),None);breaks=[]
                block(s.body,(top,breaks));emit('jump',top)
                ops[advance]=('next',key,ast.unparse(s.target),len(ops));block(s.orelse,loop)
                for index in breaks:ops[index]=('jump',len(ops))
            elif isinstance(s,ast.While):
                top=len(ops);test=emit('test',ast.unparse(s.test),None);breaks=[]
                block(s.body,(top,breaks));emit('jump',top)
                ops[test]=('test',ast.unparse(s.test),len(ops));block(s.orelse,loop)
                for index in breaks:ops[index]=('jump',len(ops))
            elif isinstance(s,ast.Break):
                if loop is None:raise ValueError('Break outside loop')
                loop[1].append(emit('jump',None))
            elif isinstance(s,ast.Continue):
                if loop is None:raise ValueError('Continue outside loop')
                emit('jump',loop[0])
            elif isinstance(s,ast.Return):emit('return',ast.unparse(s.value) if s.value else 'None')
            elif isinstance(s,(ast.Assign,ast.Expr)) and isinstance(s.value,(ast.Yield,ast.YieldFrom)):
                target=' = '.join(ast.unparse(t) for t in s.targets) if isinstance(s,ast.Assign) else None
                emit('delegate' if isinstance(s.value,ast.YieldFrom) else 'yield',
                     ast.unparse(s.value.value) if s.value.value else 'None',target)
            else:
                if any(isinstance(n,(ast.Yield,ast.YieldFrom,ast.Return,ast.Break,ast.Continue)) for n in ast.walk(s)):
                    raise ValueError('Unsupported task-program control flow: '+type(s).__name__)
                emit('exec',ast.unparse(s))
    block(function.body);emit('return','None')
    names={n.id for n in ast.walk(function) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Store)}
    return tuple(ops),names


@lru_cache(maxsize=4096)
def code(source,mode):return compile(source,'<saved-task-program>',mode)


class Continuation:
    @classmethod
    def from_generator(cls,generator):
        if isinstance(generator,cls):return generator
        if inspect.getgeneratorstate(generator)!='GEN_CREATED':raise ValueError('Task must be converted before its first instruction')
        result=cls();frame=generator.gi_frame
        result.module=frame.f_globals['__name__'];result.source=textwrap.dedent(inspect.getsource(generator.gi_code))
        instructions(result.source) # Fail before changing physical state.
        result.locals=dict(frame.f_locals);result.pc=0;result.awaiting=None;result.waiting=False
        result.child=None;result.done=False;generator.close();return result

    def evaluate(self,source,mode='eval',extra=None):
        scope=dict(vars(importlib.import_module(self.module)));scope.update(self.locals)
        if extra:scope.update(extra)
        if mode=='eval':return eval(code(source,mode),scope,scope)
        exec(code(source,mode),scope,scope)
        names=instructions(self.source)[1]|set(self.locals)
        self.locals.update({k:scope[k] for k in names if k in scope})

    def assign(self,target,value):
        if target:self.evaluate(target+' = __continuation_sent','exec',{'__continuation_sent':value})

    def send(self,value):
        if self.done:raise StopIteration
        if self.child is not None:
            try:return self.child.send(value)
            except StopIteration as end:
                self.child=None;self.assign(self.awaiting,end.value);self.awaiting=None
        elif self.waiting:
            self.assign(self.awaiting,value);self.awaiting=None;self.waiting=False
        ops=instructions(self.source)[0]
        while True:
            op=ops[self.pc];self.pc+=1;kind=op[0]
            if kind=='exec':self.evaluate(op[1],'exec')
            elif kind=='jump':self.pc=op[1]
            elif kind=='test':
                if not self.evaluate(op[1]):self.pc=op[2]
            elif kind=='iterate':self.locals[op[1]]=iter(self.evaluate(op[2]))
            elif kind=='next':
                try:item=next(self.locals[op[1]])
                except StopIteration:self.locals.pop(op[1]);self.pc=op[3]
                else:self.assign(op[2],item)
            elif kind=='yield':
                self.awaiting=op[2];self.waiting=True;return self.evaluate(op[1])
            elif kind=='delegate':
                self.child=Continuation.from_generator(self.evaluate(op[1]));self.awaiting=op[2]
                try:return self.child.send(None)
                except StopIteration as end:
                    self.child=None;self.assign(self.awaiting,end.value);self.awaiting=None
            elif kind=='return':
                self.done=True;raise StopIteration(self.evaluate(op[1]))
            else:raise AssertionError(kind)
