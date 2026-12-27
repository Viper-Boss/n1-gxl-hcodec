fn main() {
    if std::env::var_os("CARGO_FEATURE_STATIC_YUV").is_none() {
        return;
    }
    for key in ["N1_YUV_LIBDIR", "N1_JPEG_LIBDIR", "N1_CPP_LIBDIR"] {
        println!("cargo:rerun-if-env-changed={key}");
        let dir = std::env::var(key).unwrap_or_else(|_| panic!("set {key} for static-yuv"));
        println!("cargo:rustc-link-search=native={dir}");
    }
    for lib in ["yuv", "jpeg", "stdc++"] {
        println!("cargo:rustc-link-lib=static={lib}");
    }
}
