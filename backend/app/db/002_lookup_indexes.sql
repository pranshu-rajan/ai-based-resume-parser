CREATE INDEX ix_jobs_title_company ON jobs (title, company);
CREATE INDEX ix_evaluations_created_at ON evaluations (created_at);
CREATE INDEX ix_evaluations_candidate_id ON evaluations (candidate_id);
CREATE INDEX ix_evaluations_job_id ON evaluations (job_id);
