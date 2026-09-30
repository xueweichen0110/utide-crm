package com.utidebio;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@MapperScan({"com.utidebio.**.mapper"})
@EnableScheduling
public class StssApplication {

	public static void main(String[] args) {

		SpringApplication.run(StssApplication.class, args);
	}

}
