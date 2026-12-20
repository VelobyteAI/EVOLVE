#define PY_SSIZE_T_CLEAN
#define Py_LIMITED_API 0x030B0000
#include <Python.h>
#include "probe.h"

int writer_start(int,uint64_t);
void writer_stop(void);
void writer_status(uint64_t *);

static PyObject *push(PyObject *self, PyObject *args) {
    (void)self;
    Py_ssize_t n=PyTuple_Size(args);
    if (n<3 || n>10) {
        PyErr_SetString(PyExc_ValueError,"A probe expects 3 to 10 numeric fields");
        return NULL;
    }
    uint64_t v[10]={0};
    for (Py_ssize_t i=0;i<n;i++) {
        v[i]=PyLong_AsUnsignedLongLong(PyTuple_GetItem(args,i));
        if (PyErr_Occurred()) return NULL;
    }
    ProbeEvent e={v[0],v[1],v[2],v[3],v[4],v[5],v[6],v[7],v[8],v[9]};
    return PyBool_FromLong(evolve_probe_v1()->emit(&e));
}

static PyObject *record_step(PyObject *self, PyObject *const *args, Py_ssize_t count) {
    (void)self;
    if (count!=7) {
        PyErr_SetString(PyExc_ValueError,"Expected four timestamps, request, lane and row count");
        return NULL;
    }
    uint64_t x[7];
    for (int i=0;i<7;i++) {
        x[i]=PyLong_AsUnsignedLongLong(args[i]);
        if (x[i]==UINT64_MAX && PyErr_Occurred()) return NULL;
    }
    const ProbeApi *ring=evolve_probe_v1();
    ProbeEvent event={1,x[0],ring->now(),x[4],x[0],x[5],x[1],x[2],x[3],x[6]};
    return PyBool_FromLong(ring->emit(&event));
}

static PyObject *start(PyObject *self,PyObject *args) {
    (void)self;
    int fd;
    unsigned long long bytes;
    if (!PyArg_ParseTuple(args,"iK",&fd,&bytes)) return NULL;
    if (writer_start(fd,bytes)!=0) {
        PyErr_SetString(PyExc_RuntimeError,"Cannot attach the process recorder to a new trace directory");
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *status(PyObject *self, PyObject *unused) {
    (void)self;
    (void)unused;
    uint64_t v[5];
    writer_status(v);
    return Py_BuildValue("{s:K,s:K,s:K,s:K,s:K}",
        "written",(unsigned long long)v[0],"flushed",(unsigned long long)v[1],
        "dropped",(unsigned long long)v[2],"errors",(unsigned long long)v[3],
        "rotations",(unsigned long long)v[4]);
}

static PyObject *stop(PyObject *self, PyObject *unused) {
    writer_stop();
    return status(self,unused);
}

static PyMethodDef methods[]={
    {"record_step",(PyCFunction)(void (*)(void))record_step,METH_FASTCALL,NULL},
    {"emit",push,METH_VARARGS,NULL},{"start",start,METH_VARARGS,NULL},
    {"status",status,METH_NOARGS,NULL},{"stop",stop,METH_NOARGS,NULL},
    {NULL,NULL,0,NULL}
};

static struct PyModuleDef module={
    PyModuleDef_HEAD_INIT,"_evolve_probe",NULL,-1,methods,NULL,NULL,NULL,NULL
};

PyMODINIT_FUNC PyInit__evolve_probe(void) {
    PyObject *m=PyModule_Create(&module);
    if (!m) return NULL;
    PyObject *api=PyCapsule_New((void *)evolve_probe_v1(),"_evolve_probe.ProbeApi",NULL);
    if (!api || PyModule_AddObject(m,"ProbeApi",api)<0) {
        Py_XDECREF(api);
        Py_DECREF(m);
        return NULL;
    }
    return m;
}
