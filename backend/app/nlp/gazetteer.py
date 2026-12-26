"""General-purpose NER models miss most technology names, so a small curated list supplies them."""
TECHNOLOGIES = """Python|Java|JavaScript|TypeScript|Kotlin|Rust|Go language=Golang|C++|C#|SQL|HTML|CSS|Bash
Spring Boot=SpringBoot|Spring Security|Spring Data JPA|Hibernate|Django|Flask|FastAPI|Express.js|Node.js=NodeJS|Next.js=NextJS
React=ReactJS=React.js|Angular|Vue.js=VueJS|Tailwind CSS=Tailwind|Redux|Vite|GraphQL|REST API=REST APIs=RESTful API=RESTful APIs|gRPC|WebSocket=WebSockets
PostgreSQL=Postgres|MySQL|SQLite|MongoDB|Redis|Neo4j|Qdrant|Elasticsearch|Cassandra|DynamoDB|Pinecone|FAISS|pgvector
Docker|Docker Compose|Kubernetes=K8s|Terraform|Ansible|Jenkins|GitHub Actions|GitHub|GitLab|Git|Nginx|Linux
AWS=Amazon Web Services|Azure|Google Cloud=GCP|AWS Lambda|Amazon S3|EC2|CloudFront|Kafka=Apache Kafka|RabbitMQ|Celery|Apache Spark|Airflow
PyTorch|TensorFlow|Keras|scikit-learn=sklearn|spaCy|NumPy|Pandas|Hugging Face|LangChain|LlamaIndex|Ollama|MLflow|OpenCV|XGBoost|LightGBM
BERT|GPT|LoRA|QLoRA|Transformer architecture|RAG=Retrieval-Augmented Generation=retrieval augmented generation|JWT=JSON Web Token=JSON Web Tokens|OAuth=OAuth2|TLS|Prometheus|Grafana|Selenium|Playwright|JUnit|Pytest|Maven|Gradle|Wireshark|Nmap
Flyway|TanStack Query|Redux Toolkit|Testcontainers|WireMock|Amazon RDS=RDS|JSONB|GPU=GPUs|SAP|WhatsApp|asyncio|QLoRA"""

CONCEPTS = """machine learning|deep learning|neural network=neural networks|natural language processing=NLP|computer vision
reinforcement learning|transfer learning|gradient descent|overfitting|regularization|cross-validation|attention mechanism=self-attention
vector database=vector databases|knowledge graph=knowledge graphs|semantic search|hybrid search|embedding=embeddings|reranking|fine-tuning|quantization
microservices=microservice|event-driven architecture|dependency injection|load balancing|caching|rate limiting|continuous integration=CI/CD|database indexing
phishing|ransomware|SQL injection|cross-site scripting=XSS|zero trust|encryption|multi-factor authentication=MFA=two-factor authentication|least privilege
product-market fit|unit economics|customer acquisition cost=CAC|lifetime value=LTV|churn rate=churn|go-to-market strategy|subscription revenue=recurring revenue
compound interest|index fund=index funds|emergency fund|system design|spaced repetition"""

CASE_SENSITIVE = {"Go language", "Git", "React", "Rust", "Flask", "Express.js", "Angular", "RAG", "BERT", "GPT",
                  "Transformer architecture", "Celery", "Airflow", "Selenium", "TLS", "Vite", "CAC", "LTV"}


def _rows(source: str):
    for item in source.replace("\n", "|").split("|"):
        yield item.split("=")


def canonical() -> dict[str, tuple[str, str]]:
    """lower-case surface form -> (canonical name, kind)."""
    table = {}
    for source, kind in ((TECHNOLOGIES, "technology"), (CONCEPTS, "concept")):
        for names in _rows(source):
            for form in names:
                table[form.lower()] = (names[0], kind)
    return table


def patterns() -> list[dict]:
    out = []
    for source, label in ((TECHNOLOGIES, "TECHNOLOGY"), (CONCEPTS, "CONCEPT")):
        for names in _rows(source):
            for form in names:
                if names[0] in CASE_SENSITIVE or form in CASE_SENSITIVE:
                    out.append({"label": label, "pattern": form})
                else:
                    out.append({"label": label, "pattern": [{"LOWER": w} for w in _tokens(form)]})
    return out


def _tokens(form: str) -> list[str]:
    import spacy
    return [t.lower_ for t in _blank(spacy)(form)]


def _blank(spacy, cache={}):  # noqa: B006 - deliberate module-level cache
    return cache.setdefault("en", spacy.blank("en"))
