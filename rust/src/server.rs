// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Built-in local HTTP server: serves the same web workbench (embedded at build time) and the
//! same JSON API as prompt_amplifier/server.py, with the same safety rules (loopback Host check,
//! JSON-only writes, 2 MB body cap).

use crate::analyzer;
use crate::json::{self, obj, s, Json};
use crate::library::{Library, CHIPS_JSON};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::sync::{Arc, Mutex};
use std::time::Duration;

const MAX_BODY: usize = 2 * 1024 * 1024;
const CSP: &str = "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'";
const INDEX_HTML: &str = include_str!("../../prompt_amplifier/web/index.html");
const STYLE_CSS: &str = include_str!("../../prompt_amplifier/web/style.css");
const APP_JS: &str = include_str!("../../prompt_amplifier/web/app.js");
const FAVICON_SVG: &str = include_str!("../../prompt_amplifier/web/favicon.svg");

pub struct Request {
    pub method: String,
    pub path: String,
    pub query: Vec<(String, String)>,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
}

impl Request {
    fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .iter()
            .find(|(k, _)| k.eq_ignore_ascii_case(name))
            .map(|(_, v)| v.as_str())
    }
    fn q(&self, key: &str) -> String {
        self.query
            .iter()
            .find(|(k, _)| k == key)
            .map(|(_, v)| v.clone())
            .unwrap_or_default()
    }
}

pub struct Response {
    pub status: u16,
    pub ctype: String,
    pub body: Vec<u8>,
    pub extra: Vec<(String, String)>,
}

fn json_resp(status: u16, v: &Json) -> Response {
    Response {
        status,
        ctype: "application/json; charset=utf-8".into(),
        body: v.to_compact().into_bytes(),
        extra: vec![],
    }
}
fn err(status: u16, msg: &str) -> Response {
    json_resp(status, &obj(vec![("error", s(msg))]))
}

pub fn percent_decode(t: &str, plus_space: bool) -> String {
    let b = t.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' && i + 2 < b.len() {
            if let Ok(v) =
                u8::from_str_radix(std::str::from_utf8(&b[i + 1..i + 3]).unwrap_or("zz"), 16)
            {
                out.push(v);
                i += 3;
                continue;
            }
        }
        out.push(if plus_space && b[i] == b'+' {
            b' '
        } else {
            b[i]
        });
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn status_text(code: u16) -> &'static str {
    match code {
        200 => "OK",
        201 => "Created",
        400 => "Bad Request",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        413 => "Payload Too Large",
        415 => "Unsupported Media Type",
        _ => "Internal Server Error",
    }
}

pub fn host_allowed(host_header: Option<&str>, bound: &str) -> bool {
    let loopback = ["127.0.0.1", "localhost", "::1"];
    if !loopback.contains(&bound) {
        return true;
    }
    let Some(host) = host_header else {
        return false;
    };
    let host = host.trim();
    let name = if let Some(rest) = host.strip_prefix('[') {
        rest.split(']').next().unwrap_or("")
    } else if host.matches(':').count() == 1 {
        host.rsplit_once(':').map(|(h, _)| h).unwrap_or(host)
    } else {
        host
    };
    loopback.contains(&name.to_ascii_lowercase().as_str())
}

fn read_request(stream: &mut TcpStream) -> Result<Request, Response> {
    let mut reader = BufReader::new(stream);
    let mut line = String::new();
    reader
        .read_line(&mut line)
        .map_err(|_| err(400, "bad request"))?;
    let mut parts = line.split_whitespace();
    let method = parts.next().unwrap_or("").to_string();
    let target = parts.next().unwrap_or("/").to_string();
    let mut headers = Vec::new();
    let mut total = 0;
    loop {
        let mut h = String::new();
        let got = reader
            .read_line(&mut h)
            .map_err(|_| err(400, "bad request"))?;
        total += got;
        if got == 0 || h == "\r\n" || h == "\n" {
            break;
        }
        if total > 64 * 1024 {
            return Err(err(400, "headers too large"));
        }
        if let Some((k, v)) = h.split_once(':') {
            headers.push((k.trim().to_string(), v.trim().to_string()));
        }
    }
    let length: usize = headers
        .iter()
        .find(|(k, _)| k.eq_ignore_ascii_case("content-length"))
        .map(|(_, v)| v.parse().map_err(|_| err(400, "bad Content-Length")))
        .transpose()?
        .unwrap_or(0);
    if length > MAX_BODY {
        return Err(err(413, "request body too large"));
    }
    let mut body = vec![0u8; length];
    reader
        .read_exact(&mut body)
        .map_err(|_| err(400, "short body"))?;
    let (path, qs) = target.split_once('?').unwrap_or((target.as_str(), ""));
    let query = qs
        .split('&')
        .filter(|x| !x.is_empty())
        .map(|kv| {
            let (k, v) = kv.split_once('=').unwrap_or((kv, ""));
            (percent_decode(k, true), percent_decode(v, true))
        })
        .collect();
    Ok(Request {
        method,
        path: path.to_string(),
        query,
        headers,
        body,
    })
}

fn body_json(req: &Request) -> Result<Json, Response> {
    let ctype = req
        .header("Content-Type")
        .unwrap_or("")
        .split(';')
        .next()
        .unwrap_or("")
        .trim()
        .to_ascii_lowercase();
    if ctype != "application/json" {
        return Err(err(415, "Content-Type must be application/json"));
    }
    if req.body.is_empty() {
        return Ok(Json::Obj(vec![]));
    }
    let text = std::str::from_utf8(&req.body).map_err(|_| err(400, "body is not valid JSON"))?;
    json::parse(text).map_err(|_| err(400, "body is not valid JSON"))
}

fn lib_err(e: String) -> Response {
    err(
        if e.starts_with("no prompt with id") {
            404
        } else {
            400
        },
        &e,
    )
}

/// Route one request (pure function of request + store, used by the server and by tests).
pub fn handle(req: &Request, store: &str, lock: &Mutex<()>, bound: &str) -> Response {
    if !host_allowed(req.header("Host"), bound) {
        return err(403, "Host header not allowed");
    }
    let path = req.path.as_str();
    let m = req.method.as_str();
    if !path.starts_with("/api/") {
        if m != "GET" && m != "HEAD" {
            return err(405, "method not allowed");
        }
        let (ctype, body) = match path {
            "/" | "" | "/index.html" => ("text/html; charset=utf-8", INDEX_HTML),
            "/style.css" => ("text/css; charset=utf-8", STYLE_CSS),
            "/app.js" => ("text/javascript; charset=utf-8", APP_JS),
            "/favicon.svg" => ("image/svg+xml", FAVICON_SVG),
            _ => return err(404, "not found"),
        };
        return Response {
            status: 200,
            ctype: ctype.into(),
            body: body.as_bytes().to_vec(),
            extra: vec![],
        };
    }
    let parts: Vec<String> = path
        .split('/')
        .skip(2)
        .filter(|p| !p.is_empty())
        .map(|p| percent_decode(p, false))
        .collect();
    let parts: Vec<&str> = parts.iter().map(String::as_str).collect();
    let result: Result<Response, Response> = (|| match (m, parts.as_slice()) {
        ("GET" | "HEAD", ["health"]) => Ok(json_resp(
            200,
            &obj(vec![
                ("status", s("ok")),
                ("engine", s("rust")),
                ("version", s(analyzer::VERSION)),
            ]),
        )),
        ("POST", ["analyze"]) => {
            let body = body_json(req)?;
            let prompt = match body.get("prompt") {
                None => String::new(),
                Some(Json::Str(p)) => p.clone(),
                Some(_) => return Err(err(400, "prompt must be a string")),
            };
            let answers = match body.get("answers") {
                None | Some(Json::Null) => vec![],
                Some(a @ Json::Obj(_)) => analyzer::answers_from(Some(a)),
                Some(a) if !a.truthy() => vec![],
                Some(_) => return Err(err(400, "answers must be an object")),
            };
            let fmt = match body.get("format") {
                None => "plain".to_string(),
                Some(Json::Str(f)) if analyzer::FORMATS.contains(&f.as_str()) => f.clone(),
                Some(_) => return Err(err(400, "format must be plain, markdown, xml or scrawl")),
            };
            Ok(json_resp(200, &analyzer::analyze(&prompt, &fmt, &answers)))
        }
        ("GET", ["chips"]) => {
            let chips = json::parse(CHIPS_JSON).unwrap_or(Json::Arr(vec![]));
            Ok(json_resp(200, &obj(vec![("chips", chips)])))
        }
        ("GET", ["export"]) => {
            let fmt = req.q("format");
            let _g = lock.lock().unwrap_or_else(|e| e.into_inner());
            let lib = Library::open(Some(store)).map_err(lib_err)?;
            let (data, ctype, name) = match fmt.as_str() {
                "" | "json" => (
                    lib.export_json(),
                    "application/json; charset=utf-8",
                    "prompt-library.json",
                ),
                "markdown" | "md" => (
                    lib.export_markdown(),
                    "text/markdown; charset=utf-8",
                    "prompt-library.md",
                ),
                _ => return Err(err(400, "format must be json or markdown")),
            };
            Ok(Response {
                status: 200,
                ctype: ctype.into(),
                body: data.into_bytes(),
                extra: vec![(
                    "Content-Disposition".into(),
                    format!("attachment; filename=\"{}\"", name),
                )],
            })
        }
        ("POST", ["import"]) => {
            let body = body_json(req)?;
            let content = body
                .get("content")
                .and_then(Json::as_str)
                .ok_or_else(|| err(400, "content must be a string"))?;
            let fmt = body.get("format").and_then(Json::as_str).unwrap_or("json");
            let mode = body.get("mode").and_then(Json::as_str).unwrap_or("merge");
            let _g = lock.lock().unwrap_or_else(|e| e.into_inner());
            let mut lib = Library::open(Some(store)).map_err(lib_err)?;
            Ok(json_resp(
                200,
                &lib.import_data(content, fmt, mode).map_err(lib_err)?,
            ))
        }
        (_, ["library", rest @ ..]) => library(req, rest, store, lock),
        _ => Err(err(404, "unknown endpoint")),
    })();
    result.unwrap_or_else(|e| e)
}

fn library(
    req: &Request,
    rest: &[&str],
    store: &str,
    lock: &Mutex<()>,
) -> Result<Response, Response> {
    let _g = lock.lock().unwrap_or_else(|e| e.into_inner());
    let mut lib = Library::open(Some(store)).map_err(lib_err)?;
    let m = req.method.as_str();
    let list = |v: Vec<crate::library::Prompt>| Json::Arr(v.iter().map(|p| p.public()).collect());
    match (m, rest) {
        ("GET", []) => {
            let fav = matches!(req.q("favorites").as_str(), "1" | "true");
            let sort = req.q("sort");
            let items = lib
                .list(
                    &req.q("q"),
                    &req.q("folder"),
                    &req.q("tag"),
                    if sort.is_empty() { "custom" } else { &sort },
                    fav,
                )
                .map_err(lib_err)?;
            Ok(json_resp(
                200,
                &obj(vec![
                    ("prompts", list(items)),
                    ("folders", crate::json::strs(&lib.folders())),
                    ("tags", crate::json::strs(&lib.tags())),
                    ("total", crate::json::n(lib.prompts.len() as i64)),
                    ("store", Json::Str(lib.path.to_string_lossy().into_owned())),
                ]),
            ))
        }
        ("POST", []) => {
            let body = body_json(req)?;
            Ok(json_resp(201, &lib.add(&body).map_err(lib_err)?.public()))
        }
        ("POST", ["reorder"]) => {
            let body = body_json(req)?;
            let ids = match body.get("ids") {
                Some(Json::Arr(a)) if a.iter().all(|x| x.as_str().is_some()) => a
                    .iter()
                    .filter_map(|x| x.as_str().map(String::from))
                    .collect::<Vec<_>>(),
                _ => return Err(err(400, "ids must be a list of distinct prompt ids")),
            };
            Ok(json_resp(
                200,
                &obj(vec![("prompts", list(lib.reorder(&ids).map_err(lib_err)?))]),
            ))
        }
        ("GET", [id]) => Ok(json_resp(200, &lib.get(id).map_err(lib_err)?.public())),
        ("PUT" | "PATCH", [id]) => {
            let body = body_json(req)?;
            Ok(json_resp(
                200,
                &lib.update(id, &body).map_err(lib_err)?.public(),
            ))
        }
        ("DELETE", [id]) => {
            lib.delete(id).map_err(lib_err)?;
            Ok(json_resp(200, &obj(vec![("deleted", s(id))])))
        }
        ("POST", [id, "duplicate"]) => {
            body_json(req)?;
            Ok(json_resp(
                201,
                &lib.duplicate(id).map_err(lib_err)?.public(),
            ))
        }
        ("POST", [id, "use"]) => {
            body_json(req)?;
            Ok(json_resp(
                200,
                &lib.record_use(id).map_err(lib_err)?.public(),
            ))
        }
        ("GET" | "POST", _) => Err(err(404, "unknown library endpoint")),
        _ => Err(err(405, "unknown library endpoint")),
    }
}

fn write_response(stream: &mut TcpStream, resp: &Response, head_only: bool) {
    let mut head = format!(
        "HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nContent-Security-Policy: {}\r\nReferrer-Policy: no-referrer\r\nServer: PromptAmplifier-rs/{}\r\nConnection: close\r\n",
        resp.status,
        status_text(resp.status),
        resp.ctype,
        resp.body.len(),
        CSP,
        analyzer::VERSION
    );
    for (k, v) in &resp.extra {
        head.push_str(&format!("{}: {}\r\n", k, v));
    }
    head.push_str("\r\n");
    let _ = stream.write_all(head.as_bytes());
    if !head_only {
        let _ = stream.write_all(&resp.body);
    }
    let _ = stream.flush();
}

pub fn serve(host: &str, port: u16, store: Option<&str>) -> Result<(), String> {
    let lib = Library::open(store)?; // create/seed the store and fail fast on a bad file
    let store_path = lib.path.to_string_lossy().into_owned();
    let addr = if host.contains(':') {
        format!("[{}]:{}", host, port)
    } else {
        format!("{}:{}", host, port)
    };
    let listener = TcpListener::bind(&addr).map_err(|e| format!("cannot bind {}: {}", addr, e))?;
    let local = listener.local_addr().map_err(|e| e.to_string())?;
    let shown = if host == "0.0.0.0" {
        "127.0.0.1".to_string()
    } else {
        host.to_string()
    };
    println!(
        "Prompt Amplifier workbench (Rust engine) on http://{}:{}/  (Ctrl+C to stop)",
        shown,
        local.port()
    );
    let lock = Arc::new(Mutex::new(()));
    let bound = Arc::new(host.to_string());
    let store = Arc::new(store_path);
    for stream in listener.incoming() {
        let Ok(mut stream) = stream else { continue };
        let (lock, bound, store) = (Arc::clone(&lock), Arc::clone(&bound), Arc::clone(&store));
        std::thread::spawn(move || {
            let _ = stream.set_read_timeout(Some(Duration::from_secs(30)));
            match read_request(&mut stream) {
                Ok(req) => {
                    let resp = handle(&req, &store, &lock, &bound);
                    write_response(&mut stream, &resp, req.method == "HEAD");
                }
                Err(resp) => write_response(&mut stream, &resp, false),
            }
        });
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn req(method: &str, path: &str, body: &str) -> Request {
        Request {
            method: method.into(),
            path: path.into(),
            query: vec![],
            headers: vec![
                ("Host".into(), "127.0.0.1:8765".into()),
                ("Content-Type".into(), "application/json".into()),
            ],
            body: body.as_bytes().to_vec(),
        }
    }

    #[test]
    fn host_check_blocks_rebinding() {
        assert!(host_allowed(Some("127.0.0.1:8765"), "127.0.0.1"));
        assert!(host_allowed(Some("localhost"), "127.0.0.1"));
        assert!(host_allowed(Some("[::1]:80"), "127.0.0.1"));
        assert!(!host_allowed(Some("evil.example:8765"), "127.0.0.1"));
        assert!(!host_allowed(None, "127.0.0.1"));
        assert!(host_allowed(Some("anything"), "0.0.0.0"));
    }

    #[test]
    fn api_routes_and_errors() {
        let dir = std::env::temp_dir().join(format!("pa-rs-srv-{}", crate::library::new_id()));
        let store = dir.join("lib.json").to_string_lossy().into_owned();
        let lock = Mutex::new(());
        let h = |r: Request| handle(&r, &store, &lock, "127.0.0.1");
        assert_eq!(h(req("GET", "/api/health", "")).status, 200);
        assert_eq!(h(req("GET", "/", "")).status, 200);
        assert_eq!(h(req("GET", "/../etc/passwd", "")).status, 404);
        let a = h(req(
            "POST",
            "/api/analyze",
            r#"{"prompt":"Make it better"}"#,
        ));
        let v = json::parse(std::str::from_utf8(&a.body).unwrap()).unwrap();
        assert_eq!(v.get("action").unwrap().as_str(), Some("amplify"));
        let mut bad = req("POST", "/api/analyze", r#"{"prompt":"x"}"#);
        bad.headers[1].1 = "text/plain".into();
        assert_eq!(h(bad).status, 415);
        let created = h(req("POST", "/api/library", r#"{"title":"A","body":"b"}"#));
        assert_eq!(created.status, 201);
        let id = json::parse(std::str::from_utf8(&created.body).unwrap())
            .unwrap()
            .get("id")
            .unwrap()
            .as_str()
            .unwrap()
            .to_string();
        assert_eq!(
            h(req("GET", &format!("/api/library/{}", id), "")).status,
            200
        );
        assert_eq!(
            h(req("DELETE", &format!("/api/library/{}", id), "")).status,
            200
        );
        assert_eq!(
            h(req("GET", &format!("/api/library/{}", id), "")).status,
            404
        );
        let mut evil = req("GET", "/api/health", "");
        evil.headers[0].1 = "attacker.test".into();
        assert_eq!(h(evil).status, 403);
    }

    #[test]
    fn decodes_percent_escapes() {
        assert_eq!(percent_decode("a%20b+c%2", true), "a b c%2");
        assert_eq!(percent_decode("a+b", false), "a+b");
    }
}
