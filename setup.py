from setuptools import Extension, find_packages, setup

observe = "framework/native/observation/"
probe = Extension(
    "_evolve_probe",
    [observe + name + ".c" for name in ("ring", "write", "python")],
    extra_compile_args=["-std=c11", "-O3", "-pthread", "-g0"],
    extra_link_args=["-pthread"],
    py_limited_api=True,
)
setup(
    packages=[*find_packages(where="framework", include=("evolve", "evolve.*")), "evolve.contributions"],
    ext_modules=[probe],
    options={"bdist_wheel": {"py_limited_api": "cp311"}},
)
