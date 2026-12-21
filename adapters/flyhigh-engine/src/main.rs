
use anyhow::{bail, Context, Result};
use flyhigh_engine::api::{Engine, EngineOptions, Generator, Options};
use std::path::{Path, PathBuf};

struct Args {
    input: PathBuf,
    out: PathBuf,
    factor: u32,
    timing: Option<PathBuf>,
    k: Option<u32>,
    keep_static: bool,
    fast: bool,
    linear: bool,
    internal: Option<(u32, u32)>,
    model: PathBuf,
    serve: Option<PathBuf>,
    size: Option<(u32, u32)>,
    cost: Option<usize>,
}

fn size(v: &str) -> Result<(u32, u32)> {
    let (w, h) = v.split_once('x').context("a size is WxH")?;
    Ok((w.parse()?, h.parse()?))
}

fn parse() -> Result<Args> {
    let mut a = Args {
        input: PathBuf::new(),
        out: PathBuf::new(),
        factor: 2,
        timing: None,
        k: None,
        keep_static: false,
        fast: false,
        linear: false,
        internal: None,
        model: PathBuf::from(std::env::var("FH_MODEL_DIR").unwrap_or_else(|_| "models".into())),
        serve: None,
        size: None,
        cost: None,
    };
    let mut it = std::env::args().skip(1);
    while let Some(f) = it.next() {
        let mut val = || it.next().with_context(|| format!("{f} needs a value"));
        match f.as_str() {
            "--in" => a.input = val()?.into(),
            "--out" => a.out = val()?.into(),
            "--factor" => a.factor = val()?.parse()?,
            "--timing" => a.timing = Some(val()?.into()),
            "--k" => a.k = Some(val()?.parse()?),
            "--model" => a.model = val()?.into(),
            "--serve" => a.serve = Some(val()?.into()),
            "--size" => a.size = Some(size(&val()?)?),
            "--cost" => a.cost = Some(val()?.parse()?),
            "--internal" => a.internal = Some(size(&val()?)?),
            "--linear" => a.linear = true,
            "--static" => a.keep_static = true,
            "--fast" => a.fast = true,
            _ => bail!("unknown argument {f}"),
        }
    }
    if a.serve.is_none() && (a.input.as_os_str().is_empty() || (a.cost.is_none() && a.out.as_os_str().is_empty())) {
        bail!("--in and --out are required");
    }
    Ok(a)
}

fn options(a: &Args, w: u32, h: u32) -> Options {
    let mut o = Options::new(w, h);
    if let Some(k) = a.k {
        o.k = k;
    }
    if a.keep_static {
        o.keep_static = true;
    }
    o.fast_render = a.fast;
    o.linear_t = a.linear;
    if a.internal.is_some() {
        o.internal = a.internal;
    }
    o
}

fn serve(a: &Args, dir: &Path) -> Result<()> {
    use std::io::{BufRead, Write};
    let (w, h) = a.size.context("--serve needs --size WxH")?;
    let engine = Engine::load_with(&a.model, &EngineOptions::from_env())?;
    let mut gen = Generator::new(&engine, options(a, w, h))?;
    let mut out = std::io::stdout().lock();
    writeln!(out, "ready")?;
    out.flush()?;
    let px = (w * h * 4) as usize;
    for line in std::io::stdin().lock().lines() {
        if line?.trim() == "quit" {
            break;
        }
        let raw = std::fs::read(dir.join("in.rgba"))?;
        anyhow::ensure!(raw.len() >= 128 + px, "in.rgba is short");
        let outs = gen.push(&engine, &raw[128..128 + px], a.factor)?;
        let mut n = 0;
        for m in outs.iter().filter(|f| !f.real) {
            n += 1;
            std::fs::write(dir.join(format!("out_{n}.rgba")), &m.rgba)?;
        }
        writeln!(out, "ok {n}")?;
        out.flush()?;
    }
    Ok(())
}

fn cost(a: &Args, frames: &[PathBuf], n: usize) -> Result<()> {
    use flyhigh_engine::gen_tex::GenTex;
    const WARM: usize = 30;
    const DRAIN: usize = 16;
    let engine = Engine::load_with(&a.model, &EngineOptions::from_env())?;
    let gpu = &engine.gpu;
    let first = image::open(&frames[0])?.to_rgba8();
    let (w, h) = first.dimensions();
    let o = options(a, w, h);
    eprintln!("options: {o:?}");
    let mut g = GenTex::new(gpu, &engine.blob, &engine.ops, o.tex_options(), None)?;
    for (slot, p) in frames.iter().take(2).enumerate() {
        let img = image::open(p)?.to_rgba8();
        anyhow::ensure!(img.dimensions() == (w, h), "the two frames differ in size");
        g.add_input(gpu);
        gpu.queue.write_texture(
            g.ins[slot].0.as_image_copy(),
            img.as_raw(),
            wgpu::TexelCopyBufferLayout { offset: 0, bytes_per_row: Some(w * 4), rows_per_image: Some(h) },
            wgpu::Extent3d { width: w, height: h, depth_or_array_layers: 1 },
        );
    }
    for _ in 1..a.factor {
        g.add_output(gpu);
    }
    let (go, stop) = (a.input.join("go"), a.input.join("stop"));
    g.push_slot(gpu, 0)?;
    let mut made = 0usize;
    let mut source_frame = |g: &mut GenTex| -> Result<()> {
        made += 1;
        g.push_slot(gpu, made % 2)?;
        for j in 1..a.factor {
            g.generate(gpu, j as f32 / a.factor as f32, (j - 1) as usize)?;
        }
        Ok(())
    };
    for _ in 0..WARM {
        source_frame(&mut g)?;
    }
    gpu.wait_idle()?;
    println!("ready");
    let mut waited = 0;
    while !go.exists() {
        source_frame(&mut g)?;
        waited += 1;
        if waited % DRAIN == 0 {
            gpu.wait_idle()?;
        }
    }
    gpu.wait_idle()?;
    let t0 = std::time::Instant::now();
    for _ in 0..n {
        source_frame(&mut g)?;
    }
    gpu.wait_idle()?;
    println!("cost_ms {:.4}", t0.elapsed().as_secs_f64() * 1000.0 / n as f64);
    while !stop.exists() {
        source_frame(&mut g)?;
    }
    gpu.wait_idle()?;
    Ok(())
}

fn main() -> Result<()> {
    let a = parse()?;
    if let Some(dir) = a.serve.clone() {
        return serve(&a, &dir);
    }
    let mut frames: Vec<PathBuf> = std::fs::read_dir(&a.input)?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|x| x == "png"))
        .collect();
    frames.sort();
    if frames.len() < 2 {
        bail!("need at least two input frames");
    }
    if let Some(n) = a.cost {
        return cost(&a, &frames, n);
    }
    std::fs::create_dir_all(&a.out)?;
    let engine = Engine::load_with(&a.model, &EngineOptions::from_env())?;
    eprintln!("engine: {:?}", engine.info());
    let first = image::open(&frames[0])?.to_rgba8();
    let (w, h) = first.dimensions();
    let o = options(&a, w, h);
    eprintln!("options: {o:?}");
    let mut gen = Generator::new(&engine, o)?;
    let mut wall = Vec::new();
    for (i, p) in frames.iter().enumerate() {
        let img = image::open(p).with_context(|| format!("open {}", p.display()))?.to_rgba8();
        anyhow::ensure!(img.dimensions() == (w, h), "frame size changes inside the clip");
        let t0 = std::time::Instant::now();
        let outs = gen.push(&engine, img.as_raw(), a.factor)?;
        let ms = t0.elapsed().as_secs_f64() * 1000.0;
        let mids: Vec<_> = outs.iter().filter(|f| !f.real).collect();
        if i == 0 {
            continue;
        }
        anyhow::ensure!(mids.len() as u32 == a.factor - 1, "expected {} in-betweens, got {}", a.factor - 1, mids.len());
        wall.push(ms / mids.len() as f64);
        for (j, m) in mids.iter().enumerate() {
            let rgb: Vec<u8> = m.rgba.chunks_exact(4).flat_map(|p| [p[0], p[1], p[2]]).collect();
            let path = a.out.join(format!("{:06}_{}.png", i - 1, j + 1));
            image::RgbImage::from_raw(w, h, rgb).unwrap().save(&path)?;
            let expect = (j + 1) as f32 / a.factor as f32;
            anyhow::ensure!((m.phase - expect).abs() < 1e-3, "phase {} where {} was expected", m.phase, expect);
        }
    }
    if let Some(t) = a.timing {
        let warm = wall.len().min(10);
        let v = serde_json::json!({
            "wall_ms": &wall[warm..],
            "method": "Generator::push wall time per generated frame incl. upload and readback (no GPU timestamps)",
        });
        std::fs::write(t, serde_json::to_string(&v)?)?;
    }
    Ok(())
}
