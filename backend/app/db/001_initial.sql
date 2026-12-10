CREATE TABLE candidates (
	id VARCHAR(64) NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	name VARCHAR(255) NOT NULL, 
	email VARCHAR(255), 
	phone VARCHAR(64), 
	location VARCHAR(255), 
	linkedin VARCHAR(255), 
	github VARCHAR(255), 
	summary TEXT, 
	total_experience_years FLOAT, 
	skills JSON, 
	experiences JSON, 
	education JSON, 
	projects JSON, 
	certifications JSON, 
	raw_text TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE jobs (
	id VARCHAR(64) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	company VARCHAR(255), 
	role VARCHAR(255), 
	required_skills JSON, 
	preferred_skills JSON, 
	minimum_experience FLOAT, 
	education_requirements JSON, 
	responsibilities JSON, 
	raw_text TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id)
);

CREATE TABLE evaluations (
	id VARCHAR(64) NOT NULL, 
	job_id VARCHAR(64), 
	candidate_id VARCHAR(64) NOT NULL, 
	candidate_name VARCHAR(255) NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	overall_score FLOAT NOT NULL, 
	match_tier VARCHAR(64) NOT NULL, 
	skills_score FLOAT, 
	experience_score FLOAT, 
	education_score FLOAT, 
	impact_score FLOAT, 
	trajectory_score FLOAT, 
	semantic_similarity FLOAT, 
	matching_skills JSON, 
	missing_skills JSON, 
	experience_match BOOLEAN, 
	experience_summary TEXT, 
	strengths JSON, 
	red_flags JSON, 
	recommended_interview_questions JSON, 
	verdict TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(job_id) REFERENCES jobs (id), 
	FOREIGN KEY(candidate_id) REFERENCES candidates (id)
);

CREATE INDEX ix_candidates_email ON candidates (email);
