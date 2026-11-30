#!/usr/bin/env python

# -*- coding: utf-8 -*-
# @Time    : 2026/11/30 21:57
# @Author  : daniel
# @File    : fix_image_paths.py
# @Project : daniel_learnings

"""
Description: 
"""

from pathlib import Path
import posixpath
import re
from urllib.parse import quote, urlsplit, urlunsplit


def on_page_markdown(markdown, page, config, files):
    """
    自动修正 Markdown 图片和 HTML img 的路径。

    普通文档：
        docs/xxx/assets/a.png
        -> site/xxx/assets/a.png

    Blog 文章：
        docs/blog/posts/category/assets/a.png
        -> site/blog/category/assets/a.png

    不修改原始 Markdown 文件。
    """

    docs_dir = Path(config.docs_dir)
    source_file = page.file.src_path

    def resolve_image_path(image_path):
        # 不处理网络图片、根路径和 data URI
        if (
            not image_path
            or image_path.startswith(("/", "#"))
            or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", image_path)
        ):
            return image_path

        # 分离 query 和 fragment
        parsed = urlsplit(image_path)
        original_path = parsed.path

        if not original_path:
            return image_path

        # 根据 Markdown 文件位置，计算图片在 docs 中的位置
        source_image = posixpath.normpath(
            posixpath.join(
                posixpath.dirname(source_file),
                original_path
            )
        )

        # 防止路径越出 docs 目录
        if source_image.startswith("../"):
            return image_path

        # 图片必须真实存在
        if not (docs_dir / source_image).is_file():
            return image_path

        # Blog 插件会把 blog/posts/<分类>/ 映射到 blog/<分类>/
        if source_image.startswith("blog/posts/"):
            output_image = "blog/" + source_image[len("blog/posts/"):]
        else:
            output_image = source_image

        # 计算相对于最终页面 URL 的路径
        page_url = page.url

        if page_url.endswith("/"):
            page_directory = page_url.rstrip("/")
        else:
            page_directory = posixpath.dirname(page_url)

        relative_path = posixpath.relpath(
            output_image,
            start=page_directory
        )

        # URL 编码，保留目录分隔符
        relative_path = quote(relative_path, safe="/")

        return urlunsplit((
            "",
            "",
            relative_path,
            parsed.query,
            parsed.fragment
        ))

    # 处理 Markdown 图片：![alt](./assets/image.png)
    markdown_pattern = re.compile(
        r'(!\[[^\]]*\]\()(<[^>]+>|[^)\s]+)'
    )

    def replace_markdown_image(match):
        prefix = match.group(1)
        image_path = match.group(2)

        if image_path.startswith("<") and image_path.endswith(">"):
            path = image_path[1:-1]
            return prefix + "<" + resolve_image_path(path) + ">"

        return prefix + resolve_image_path(image_path)

    markdown = markdown_pattern.sub(
        replace_markdown_image,
        markdown
    )

    # 处理 HTML 图片：<img src="./assets/image.png">
    html_pattern = re.compile(
        r'(<img\b[^>]*?\bsrc\s*=\s*)(["\'])(.*?)\2',
        re.IGNORECASE
    )

    def replace_html_image(match):
        return (
            match.group(1)
            + match.group(2)
            + resolve_image_path(match.group(3))
            + match.group(2)
        )

    markdown = html_pattern.sub(replace_html_image, markdown)

    return markdown
