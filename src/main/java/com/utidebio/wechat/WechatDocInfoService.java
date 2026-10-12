package com.utidebio.wechat;

import com.alibaba.fastjson2.JSONObject;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;

/**
 * 企业微信或取接口，封装了获取token， 获取部门， 获取用户， 获取智能表格的api
 */
public class WechatDocInfoService {

    private static String accessToken = "J_GKcekFwz0VC-mER93AwFkH6XxtnPRnorCi54tNDtOj5UO4xmvztHh5z2Su51ldUvqgxya3J6HZvSjanbRisU-GUMkolDiwYidUsY_mKR9PRhwv1o0nwLDbS2bra6G4jen06T0j4LemXZ33ocOzsp4maBtz7DLH8Qsy2Y3sQULuHMIMqx2sH61X422rDpT-jH_EydjL5jF6rOLBSuCnrg";

    public static String getAccessToken() {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid=ww458c01d5fd87971d&corpsecret=EYyuVH3w0TQkRzafSfP6Tm4JXYgHOGtIMUYsdGNJ9RM";

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .GET()
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
            return JSONObject.parseObject(response.body()).getString("access_token");
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    public static void getDepartment() {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/department/list?access_token=" + accessToken;

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .GET()
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    /**
     * 获取部门用户
     */
    public static void getDeptUser(String deptId) {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/user/simplelist?access_token="+accessToken+"&department_id="+deptId+"&fetch_child=1";

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .GET()
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    /**
     *
     * @param docType 文档类型, 3:文档 4:表格 10:智能表格 11:智能文档
     * @param docName 文档名字（注意：文件名最多填255个字符, 超过255个字符会被截断）
     * @param admin_users 文档管理员userid
     */
    public static void createDoc(int docType, String docName, String admin_users) {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/create_doc?access_token="+accessToken;

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        String jsonBody = "{"
                + "\"doc_type\":\"" + docType + "\","
                + "\"doc_name\":\"" + docName + "\","
                + "\"admin_users\":[\"" + admin_users + "\"]"
                + "}";

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    /**
     * 查询智能表格的信息，
     * @param docId
     * @param type  type=base 基本信息   type=sheet 工作表信息
     */
    public static void getDocSchema(String docId, String type) {

        String URL = null;
        if("base".equals(type)) {
            URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/get_doc_base_info?access_token=" + accessToken;
        }else if("sheet".equals(type)) {
            URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/get_sheet?access_token=" + accessToken;
        }else{
            throw new RuntimeException("不支持的查询类型");
        }

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        String jsonBody = "{"
                + "\"docid\":\"" + docId + "\""
                + "}";

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    public static void getSheetColumn(String docId, String sheetId) {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/get_fields?access_token="+accessToken;

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        String jsonBody = "{"
                + "\"docid\":\"" + docId + "\","
                + "\"sheet_id\":\"" + sheetId + "\""
                + "}";

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    /**
     * 获取表格数据接口
     * @param docId
     * @param sheetId
     * return total表示总数据数量， has_more是否有下一页  next查询下一页时传递的参数
     */
    public static void getSheetData(String docId, String sheetId) {

        String URL = "https://qyapi.weixin.qq.com/cgi-bin/wedoc/smartsheet/get_records?access_token="+accessToken;

        HttpClient client = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(15))
                .build();

        String jsonBody = "{"
                + "\"docid\":\"" + docId + "\","
                + "\"sheet_id\":\"" + sheetId + "\","
                + "\"limit\":" + 2 + ","
                + "\"offset\":" + 3
                + "}";

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(URL))
                .timeout(Duration.ofSeconds(30))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        try {
            HttpResponse<String> response = client.send(
                    request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
            if (response.statusCode() != 200) {
                throw new RuntimeException("HTTP error" + response.statusCode() + ": " + response.body());
            }

            System.out.println(response.body());
        } catch (IOException e) {
            throw new RuntimeException(e);
        } catch (InterruptedException e) {
            throw new RuntimeException(e);
        }
    }

    public static void main(String[] args) {
        getAccessToken();
//        getDepartment();
//        getDeptUser("47");
//        createDoc(10, "代码添加的文档", "XuHaoBo");   //dc4Wej-aXMkjdgs0UYOOD_cBRRJy2H8aZdOETdkSeLOvvT5A6y3c1fxZfkJNfAJRwBmmXVIRFrUwtVKb4NMJocGA
//        getDocSchema("dc4Wej-aXMkjdgs0UYOOD_cBRRJy2H8aZdOETdkSeLOvvT5A6y3c1fxZfkJNfAJRwBmmXVIRFrUwtVKb4NMJocGA", "base");
//        getDocSchema("dc4Wej-aXMkjdgs0UYOOD_cBRRJy2H8aZdOETdkSeLOvvT5A6y3c1fxZfkJNfAJRwBmmXVIRFrUwtVKb4NMJocGA", "sheet");  //[{"sheet_id":"q979lj","title":"我的表格","is_visible":true,"type":"smartsheet"},{"sheet_id":"tVMEOX","title":"智能表1","is_visible":true,"type":"smartsheet"}]
//        getSheetColumn("dc4Wej-aXMkjdgs0UYOOD_cBRRJy2H8aZdOETdkSeLOvvT5A6y3c1fxZfkJNfAJRwBmmXVIRFrUwtVKb4NMJocGA", "q979lj");
//        getSheetData("dc4Wej-aXMkjdgs0UYOOD_cBRRJy2H8aZdOETdkSeLOvvT5A6y3c1fxZfkJNfAJRwBmmXVIRFrUwtVKb4NMJocGA", "q979lj");
    }
}
