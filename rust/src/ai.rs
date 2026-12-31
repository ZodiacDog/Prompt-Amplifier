// SPDX-License-Identifier: Apache-2.0
// Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
// Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
//! Optional, opt-in AI rewrite through an OpenAI-compatible chat endpoint over plain http://
//! (Ollama, LM Studio, vLLM, llama.cpp on your own machine or LAN). The Rust standard library has
//! no TLS, so https:// endpoints need the Python engine (prompt-amp amplify --ai-rewrite).

use crate::json::{self, obj, s, Json};
use std::io::{Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::time::Duration;

pub const SYSTEM_PROMPT: &str = "You rewrite prompts so an AI model understands them exactly. Keep the user's intent, facts, voice and every requirement they stated. Do not add new requirements, personas or filler such as 'act as an expert'. Keep any [bracketed] placeholder that still needs the user's input. Return only the rewritten prompt, with no commentary.";

pub fn build_request(prompt: &str, analysis: &Json, model: &str) -> Json {
    let gaps: Vec<String> = analysis
        .get("gaps")
        .and_then(Json::as_arr)
        .map(|g| {
            g.iter()
                .map(|x| {
                    format!(
                        "{}: {}",
                        x.get("code").and_then(Json::as_str).unwrap_or(""),
                        x.get("why").and_then(Json::as_str).unwrap_or("")
                    )
                })
                .collect()
        })
        .unwrap_or_default();
    let gaps = if gaps.is_empty() {
        "none".to_string()
    } else {
        gaps.join("; ")
    };
    let amplified = analysis
        .get("amplified")
        .and_then(Json::as_str)
        .unwrap_or(prompt);
    let user = format!(
        "Original prompt:\n{}\n\nDeterministic analysis found these gaps: {}\n\nAmplified draft:\n{}\n\nRewrite the amplified draft.",
        prompt, gaps, amplified
    );
    obj(vec![
        ("model", s(model)),
        ("temperature", Json::Num(0.0)),
        ("stream", Json::Bool(false)),
        (
            "messages",
            Json::Arr(vec![
                obj(vec![("role", s("system")), ("content", s(SYSTEM_PROMPT))]),
                obj(vec![("role", s("user")), ("content", s(&user))]),
            ]),
        ),
    ])
}

fn decode_chunked(mut body: &[u8]) -> Vec<u8> {
    let mut out = Vec::new();
    while let Some(pos) = body.windows(2).position(|w| w == b"\r\n") {
        let size_txt = String::from_utf8_lossy(&body[..pos]);
        let size =
            usize::from_str_radix(size_txt.split(';').next().unwrap_or("").trim(), 16).unwrap_or(0);
        if size == 0 || pos + 2 + size > body.len() {
            break;
        }
        out.extend_from_slice(&body[pos + 2..pos + 2 + size]);
        body = &body[(pos + 4 + size).min(body.len())..];
    }
    out
}

/// POST <endpoint>/chat/completions and return choices[0].message.content.
pub fn ai_rewrite(
    prompt: &str,
    analysis: &Json,
    endpoint: &str,
    model: &str,
    api_key: &str,
) -> Result<String, String> {
    let rest = endpoint.strip_prefix("http://").ok_or(
        "the Rust engine supports http:// endpoints only (use the Python engine for https://)",
    )?;
    let (hostport, base) = rest
        .split_once('/')
        .map(|(h, p)| (h, format!("/{}", p)))
        .unwrap_or((rest, String::new()));
    let hostport = if hostport.contains(':') {
        hostport.to_string()
    } else {
        format!("{}:80", hostport)
    };
    let path = format!("{}/chat/completions", base.trim_end_matches('/'));
    let payload = build_request(prompt, analysis, model).to_compact();
    let addr = hostport
        .to_socket_addrs()
        .map_err(|e| format!("cannot resolve {}: {}", hostport, e))?
        .next()
        .ok_or("no address")?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_secs(10))
        .map_err(|e| format!("could not reach {}: {}", endpoint, e))?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(120)));
    let auth = if api_key.is_empty() {
        String::new()
    } else {
        format!("Authorization: Bearer {}\r\n", api_key)
    };
    let req = format!(
        "POST {} HTTP/1.1\r\nHost: {}\r\nContent-Type: application/json\r\nAccept: application/json\r\nContent-Length: {}\r\n{}Connection: close\r\n\r\n{}",
        path,
        hostport,
        payload.len(),
        auth,
        payload
    );
    stream
        .write_all(req.as_bytes())
        .map_err(|e| e.to_string())?;
    let mut raw = Vec::new();
    stream.read_to_end(&mut raw).map_err(|e| e.to_string())?;
    let split = raw
        .windows(4)
        .position(|w| w == b"\r\n\r\n")
        .ok_or("malformed HTTP response")?;
    let head = String::from_utf8_lossy(&raw[..split]).to_string();
    let status: u16 = head
        .split_whitespace()
        .nth(1)
        .and_then(|c| c.parse().ok())
        .unwrap_or(0);
    if status != 200 {
        return Err(format!("endpoint returned HTTP {}", status));
    }
    let mut body = raw[split + 4..].to_vec();
    if head
        .to_ascii_lowercase()
        .contains("transfer-encoding: chunked")
    {
        body = decode_chunked(&body);
    }
    let v = json::parse(&String::from_utf8_lossy(&body))
        .map_err(|_| "endpoint did not return JSON".to_string())?;
    let text = v
        .get("choices")
        .and_then(Json::as_arr)
        .and_then(|c| c.first())
        .and_then(|c| c.get("message"))
        .and_then(|m| m.get("content"))
        .and_then(Json::as_str)
        .ok_or("response has no choices[0].message.content")?;
    if text.trim().is_empty() {
        return Err("endpoint returned an empty rewrite".into());
    }
    Ok(text.trim().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn rewrites_through_a_local_mock_endpoint() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let handle = std::thread::spawn(move || {
            let (mut s, _) = listener.accept().unwrap();
            let mut buf = vec![0u8; 65536];
            let mut got = Vec::new();
            loop {
                let k = s.read(&mut buf).unwrap();
                got.extend_from_slice(&buf[..k]);
                let txt = String::from_utf8_lossy(&got).to_string();
                if let Some(p) = txt.find("\r\n\r\n") {
                    let len: usize = txt
                        .lines()
                        .find_map(|l| l.strip_prefix("Content-Length: "))
                        .unwrap()
                        .trim()
                        .parse()
                        .unwrap();
                    if got.len() >= p + 4 + len {
                        break;
                    }
                }
            }
            let body = r#"{"choices":[{"message":{"content":"  Rewritten prompt  "}}]}"#;
            let resp = format!("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n{:x}\r\n{}\r\n0\r\n\r\n", body.len(), body);
            s.write_all(resp.as_bytes()).unwrap();
            String::from_utf8_lossy(&got).to_string()
        });
        let analysis = crate::analyzer::analyze("Make it better", "plain", &[]);
        let out = ai_rewrite(
            "Make it better",
            &analysis,
            &format!("http://127.0.0.1:{}/v1", port),
            "m",
            "k",
        )
        .unwrap();
        assert_eq!(out, "Rewritten prompt");
        let request = handle.join().unwrap();
        assert!(request.starts_with("POST /v1/chat/completions HTTP/1.1"));
        assert!(request.contains("Authorization: Bearer k"));
    }

    #[test]
    fn https_is_refused_with_a_clear_message() {
        let a = Json::Obj(vec![]);
        assert!(ai_rewrite("x", &a, "https://api.example.com/v1", "m", "")
            .unwrap_err()
            .contains("http://"));
    }
}
