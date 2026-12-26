# Testing Spring Boot applications

Slice tests keep the feedback loop short. Use WebMvcTest for controllers and DataJpaTest for repositories, and keep full SpringBootTest runs for a few critical flows. Testcontainers starts a real PostgreSQL in Docker, which catches SQL dialect bugs that H2 hides. Mock external HTTP calls with WireMock. The complete suite takes four minutes in GitHub Actions, and slice tests alone take 35 seconds.
