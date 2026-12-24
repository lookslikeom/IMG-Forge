// Configures Identity’s Kotlin build, dependencies and generation of Java classes from shared Protobuf files.

import com.google.protobuf.gradle.*

plugins {
	kotlin("jvm") version "2.4.21"
	kotlin("plugin.spring") version "2.4.21"
	id("com.google.protobuf") version "0.10.0"
	id("org.springframework.boot") version "4.2.1"
	id("io.spring.dependency-management") version "1.1.7"
}

group = "forge"
version = "0.0.1-SNAPSHOT"

java {
	toolchain {
		languageVersion = JavaLanguageVersion.of(21)
	}
}

repositories {
	mavenCentral()
}

dependencies {
	implementation("org.springframework.boot:spring-boot-starter-webmvc")
	implementation("org.springframework.boot:spring-boot-starter-grpc-server")
	implementation("org.springframework.security:spring-security-oauth2-jose")
	implementation("io.grpc:grpc-protobuf")
	implementation("io.grpc:grpc-stub")
	implementation("org.springframework.boot:spring-boot-starter-jdbc")
	implementation("org.springframework.amqp:spring-rabbit")
	implementation("org.springframework.boot:spring-boot-starter-flyway")
	runtimeOnly("org.flywaydb:flyway-database-postgresql")
	runtimeOnly("org.postgresql:postgresql")
	implementation("org.jetbrains.kotlin:kotlin-reflect")
	implementation("tools.jackson.module:jackson-module-kotlin")
}

// Read the same contracts used by Tracker and the Gateway.
sourceSets {
	main {
		proto {
			srcDir("../../forge-contracts/proto")
		}
	}
}

// Generate message classes and gRPC interfaces during the build.
protobuf {
	protoc {
		artifact = "com.google.protobuf:protoc:4.36.2"
	}
	plugins {
		id("grpc") {
			artifact = "io.grpc:protoc-gen-grpc-java:1.84.1"
		}
	}
}

kotlin {
	compilerOptions {
		freeCompilerArgs.addAll("-Xjsr305=strict")
	}
}
