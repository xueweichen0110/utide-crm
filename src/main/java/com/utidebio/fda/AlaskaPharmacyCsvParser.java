package com.utidebio.fda;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.utidebio.bean.Customer;
import com.opencsv.CSVReader;
import java.io.FileReader;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;

import com.utidebio.bean.Customer;
import com.opencsv.CSVReader;
import com.utidebio.db.mapper.CustomerMapper;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.Resource;
import org.springframework.stereotype.Component;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;

/**
 * Alaska 州同步数据
 */
@Component
public class AlaskaPharmacyCsvParser {

    @Resource
    private CustomerMapper customerMapper;

    //文件下载路径，不能用代码下载，有反爬虫机制，通过动态表单提交请求，需要携带页面的 Cookie、`__RequestVerificationToken` 防伪令牌（[ASP.NET](https://ASP.NET) MVC 网站的防 CSRF）
    private String downloadUrl = "https://www.commerce.alaska.gov/cbp/main/DbDownload/ProfessionalLicenseDownload";

    /**
     * 读取resources下 AlaskaPharmacyDownload.csv
     * 只过滤 ProfType=Pharmacy 的行，封装Customer实体
     * @return List<Customer>
     * @throws Exception
     */
//    @PostConstruct
    public void parsePharmacyRecords() throws Exception {
        // 从classpath读取resources下的csv
        try (InputStream is = AlaskaPharmacyCsvParser.class.getClassLoader().getResourceAsStream("AlaskaPharmacyDownload.csv");
             InputStreamReader isr = new InputStreamReader(is);
             CSVReader reader = new CSVReader(isr)) {

            String[] headers = reader.readNext();
            int idx_ProfType = getIndex(headers, "ProfType");
            int idx_LicenseNum = getIndex(headers, "LicenseNum");
            int idx_DBA = getIndex(headers, "DBA");
            int idx_ADDRESS1 = getIndex(headers, "ADDRESS1");
            int idx_ADDRESS2 = getIndex(headers, "ADDRESS2");
            int idx_CITY = getIndex(headers, "CITY");
            int idx_STATE = getIndex(headers, "STATE");

            String[] line;
            while ((line = reader.readNext()) != null) {
                String profType = safeGet(line, idx_ProfType);
                if (!"Pharmacy".equals(profType)) {
                    continue;
                }

                Customer customer = new Customer();
                customer.setCustomerId("DBCUST-"+safeGet(line, idx_LicenseNum));
                customer.setCustomerName(safeGet(line, idx_DBA));
                if(customer.getCustomerName() == null){
                    continue;
                }
                customer.setCustomerType("503A Pharmacy");
                customer.setCountry("United States");

                customer.setState(safeGet(line, idx_STATE));
                if(customer.getState() == null){
                    continue;
                }
                customer.setCity(safeGet(line, idx_CITY));

                String addr1 = safeGet(line, idx_ADDRESS1);
                String addr2 = safeGet(line, idx_ADDRESS2);
                String fullAddr = addr1;
                if (fullAddr == null || fullAddr.isBlank()) {
                    fullAddr = addr2;
                }
                customer.setAddress(fullAddr);

                customer.setCounty(null);
                customer.setPhone(null);
                customer.setEmail(null);

                customer.setSource("FDA WEBSITE");
                customer.setSourceUrl(null);
                customer.setSyncTime(new Date());

                customer.setEnteredAiScreening(null);
                customer.setAiLeadRecordId(null);
                customer.setSyncWechat(false);

                LambdaQueryWrapper<Customer> customerLambdaQueryWrapper = new LambdaQueryWrapper<>();
                customerLambdaQueryWrapper.eq(Customer::getCustomerName, customer.getCustomerName());
                boolean existFlag = customerMapper.exists(customerLambdaQueryWrapper);
                if(!existFlag){
                    customerMapper.insert(customer);
//                    System.out.println(customer);
                }
            }
        }

    }

    private static int getIndex(String[] headers, String colName) {
        if (headers == null) return -1;
        for (int i = 0; i < headers.length; i++) {
            if (colName.equalsIgnoreCase(headers[i].trim())) {
                return i;
            }
        }
        return -1;
    }

    private static String safeGet(String[] row, int index) {
        if (index < 0 || index >= row.length) return null;
        String val = row[index];
        if (val == null || val.isBlank()) {
            return null;
        }
        return val.trim();
    }

}
