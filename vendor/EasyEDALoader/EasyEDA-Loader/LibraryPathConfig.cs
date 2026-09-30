using Newtonsoft.Json;
using System;
using System.IO;

namespace EasyEDA_Loader
{
    internal sealed class LibraryPathConfig
    {
        [JsonProperty("schlib")]
        public string SchLib { get; set; }

        [JsonProperty("pcblib")]
        public string PcbLib { get; set; }

        public static string ConfigPath => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "EasyEDALoader",
            "library-paths.json");

        public static LibraryPathConfig Load()
        {
            LibraryPathConfig config = null;
            if (File.Exists(ConfigPath))
            {
                try
                {
                    config = JsonConvert.DeserializeObject<LibraryPathConfig>(File.ReadAllText(ConfigPath));
                }
                catch (Exception ex)
                {
                    throw new InvalidOperationException(
                        $"Không thể đọc cấu hình thư viện tại '{ConfigPath}'. " +
                        "Hãy chạy Chon-Thu-Vien.cmd để lưu lại cấu hình. Chi tiết: " + ex.Message,
                        ex);
                }
            }

            if (config == null || string.IsNullOrWhiteSpace(config.SchLib) || string.IsNullOrWhiteSpace(config.PcbLib))
            {
                string defaultDirectory = Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
                    "AltiumEE");
                Directory.CreateDirectory(defaultDirectory);
                config = new LibraryPathConfig
                {
                    SchLib = Path.Combine(defaultDirectory, "EasyEDA.schlib"),
                    PcbLib = Path.Combine(defaultDirectory, "EasyEDA.pcblib")
                };
            }

            config.SchLib = Validate(config.SchLib, ".SchLib", "SchLib");
            config.PcbLib = Validate(config.PcbLib, ".PcbLib", "PcbLib");
            return config;
        }

        private static string Validate(string path, string expectedExtension, string label)
        {
            if (!Path.IsPathRooted(path))
                throw new InvalidOperationException($"Đường dẫn {label} phải là đường dẫn đầy đủ: '{path}'.");

            string fullPath = Path.GetFullPath(path);
            if (!string.Equals(Path.GetExtension(fullPath), expectedExtension, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException($"Đường dẫn {label} phải trỏ tới file {expectedExtension}: '{fullPath}'.");

            // EasyEDALoader can create only its original default files. A user-selected
            // target must already exist so that a typo never creates a library elsewhere.
            bool isDefault = string.Equals(Path.GetFileName(fullPath), "EasyEDA" + expectedExtension, StringComparison.OrdinalIgnoreCase)
                && string.Equals(Path.GetFileName(Path.GetDirectoryName(fullPath)), "AltiumEE", StringComparison.OrdinalIgnoreCase);
            if (!isDefault && !File.Exists(fullPath))
                throw new FileNotFoundException($"Không tìm thấy thư viện {label}: '{fullPath}'.", fullPath);

            return fullPath;
        }
    }
}
