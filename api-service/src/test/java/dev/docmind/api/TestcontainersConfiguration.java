package dev.docmind.api;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Import;

/**
 * Full set of throwaway infrastructure for whole-app tests ({@code @SpringBootTest}).
 * Slice tests import only the container they need, e.g. {@link PostgresTestConfiguration}.
 */
@TestConfiguration(proxyBeanMethods = false)
@Import({ PostgresTestConfiguration.class, RabbitTestConfiguration.class })
public class TestcontainersConfiguration {

}
