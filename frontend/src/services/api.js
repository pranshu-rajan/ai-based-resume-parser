const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

export function getCustomApiKey() {
  localStorage.removeItem("groq_api_key");
  return sessionStorage.getItem("groq_api_key") || "";
}

export function setCustomApiKey(key) {
  if (key) {
    sessionStorage.setItem("groq_api_key", key);
  } else {
    sessionStorage.removeItem("groq_api_key");
  }
}

export function getGroqModel() {
  return sessionStorage.getItem("groq_model") || "";
}

export function setGroqModel(model) {
  if (model) {
    sessionStorage.setItem("groq_model", model);
  } else {
    sessionStorage.removeItem("groq_model");
  }
}

export function getDocsUrl() {
  return API_BASE.replace(/\/api\/v1\/?$/, "") + "/docs";
}

function getHeaders() {
  const headers = {};
  const model = getGroqModel();
  if (model) {
    headers["X-Groq-Model"] = model;
  }
  return headers;
}

export async function fetchServerHealth() {
  try {
    const rootUrl = API_BASE.replace(/\/api\/v1\/?$/, "");
    const res = await fetch(`${rootUrl}/health`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

export async function fetchJobTemplates() {
  const res = await fetch(`${API_BASE}/jobs/templates`);
  if (!res.ok) throw new Error("Failed to fetch job templates");
  return res.json();
}

export async function parseJobDescription(raw_text, title = "") {
  const res = await fetch(`${API_BASE}/jobs/parse`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders()
    },
    body: JSON.stringify({ raw_text, title })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to parse job description");
  }
  return res.json();
}

export async function parseSample(filename) {
  const res = await fetch(API_BASE + "/parser/parse-sample/" + encodeURIComponent(filename), {method: "POST", headers: getHeaders()});
  if (!res.ok) throw new Error("Could not read the selected sample.");
  return res.json();
}

export async function fetchSampleResumes() {
  const res = await fetch(`${API_BASE}/parser/samples`);
  if (!res.ok) throw new Error("Failed to fetch sample resumes");
  return res.json();
}

export async function parseResumeFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  const res = await fetch(`${API_BASE}/parser/parse-file`, {
    method: "POST",
    headers: getHeaders(),
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to parse resume file");
  }
  return res.json();
}

export async function evaluateBatchSamples(job, sampleFilenames, rubric) {
  const res = await fetch(`${API_BASE}/match/batch-evaluate-samples`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders()
    },
    body: JSON.stringify({
      job,
      sample_filenames: sampleFilenames,
      rubric
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = err.error?.message ?? err.detail;
    throw Object.assign(new Error(detail?.message || detail || "Failed to evaluate sample resumes"), { failures: detail?.failures || [] });
  }
  return res.json();
}

export async function evaluateBatchFiles(files, job, rubric) {
  const formData = new FormData();
  files.forEach(file => {
    formData.append("files", file);
  });
  formData.append("job_json", JSON.stringify(job));
  if (rubric) {
    formData.append("rubric_json", JSON.stringify(rubric));
  }

  const res = await fetch(`${API_BASE}/match/batch-evaluate-files`, {
    method: "POST",
    headers: getHeaders(),
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    const detail = err.error?.message ?? err.detail;
    throw Object.assign(new Error(detail?.message || detail || "Failed to batch evaluate uploaded files"), { failures: detail?.failures || [] });
  }
  return res.json();
}

export async function optimizeResumeATS(resume, job) {
  const res = await fetch(`${API_BASE}/ats/optimize`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders()
    },
    body: JSON.stringify({ resume, job })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to run ATS optimizer");
  }
  return res.json();
}

export async function streamOptimizeResumeATS(resume, job, onChunk) {
  const res = await fetch(`${API_BASE}/ats/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders()
    },
    body: JSON.stringify({ resume, job })
  });

  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to stream ATS analysis");
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let fullText = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    const chunk = decoder.decode(value, { stream: true });
    fullText += chunk;
    if (onChunk) {
      onChunk(chunk, fullText);
    }
  }

  return fullText;
}

export async function fetchGroqModels() {
  const res = await fetch(`${API_BASE}/groq/models`);
  if (!res.ok) throw new Error("Failed to fetch Groq models");
  return res.json();
}

export async function verifyGroqKey() {
  const res = await fetch(`${API_BASE}/groq/verify`, {
    method: "POST",
    headers: getHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to verify Groq API key");
  }
  return res.json();
}

export async function generateInterviewQuestions(resume, job, missingSkills = []) {
  const res = await fetch(`${API_BASE}/match/interview-questions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders(),
    },
    body: JSON.stringify({ resume, job, missing_skills: missingSkills }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to generate interview questions");
  }
  return res.json();
}

export async function aiOptimizeResumeATS(resume, job) {
  const res = await fetch(`${API_BASE}/ats/ai-optimize`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders(),
    },
    body: JSON.stringify({ resume, job }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to run AI resume enhancement");
  }
  return res.json();
}

export async function compareCandidatesAI(candidateA, candidateB, job) {
  const res = await fetch(`${API_BASE}/match/compare-ai`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders(),
    },
    body: JSON.stringify({
      candidate_a: candidateA,
      candidate_b: candidateB,
      job,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to synthesize comparison");
  }
  return res.json();
}

export async function generateCoverLetter(resume, job, tone = "concise") {
  const res = await fetch(`${API_BASE}/ats/cover-letter`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...getHeaders(),
    },
    body: JSON.stringify({ resume, job, tone }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.error?.message || err.detail || "Failed to draft cover letter");
  }
  return res.json();
}
