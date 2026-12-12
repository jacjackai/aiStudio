import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface MarkdownViewProps {
  content: string;
  className?: string;
}

export const MarkdownView: React.FC<MarkdownViewProps> = ({
  content,
  className = '',
}) => {
  return (
    <div className={`space-y-4 text-sm leading-7 text-slate-700 ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          h1: ({ children }) => (
            <h1 className="border-b border-slate-200 pb-3 text-xl font-bold tracking-tight text-slate-900">
              {children}
            </h1>
          ),
          h2: ({ children }) => (
            <h2 className="pt-4 text-base font-semibold text-slate-900">
              {children}
            </h2>
          ),
          h3: ({ children }) => (
            <h3 className="pt-2 text-sm font-semibold text-slate-800">
              {children}
            </h3>
          ),
          p: ({ children }) => <p className="leading-7 text-slate-700">{children}</p>,
          ul: ({ children }) => (
            <ul className="list-disc space-y-1.5 pl-5 text-slate-700">{children}</ul>
          ),
          ol: ({ children }) => (
            <ol className="list-decimal space-y-1.5 pl-5 text-slate-700">{children}</ol>
          ),
          blockquote: ({ children }) => (
            <blockquote className="rounded-lg bg-slate-50 px-4 py-3 text-slate-700">
              {children}
            </blockquote>
          ),
          code: ({ children, className: codeClass }) => {
            const isBlock = Boolean(codeClass);
            if (isBlock) {
              return (
                <code className="block overflow-x-auto rounded-lg bg-slate-50 p-3 font-mono text-xs text-slate-800">
                  {children}
                </code>
              );
            }
            return (
              <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-xs text-slate-800">
                {children}
              </code>
            );
          },
          table: ({ children }) => (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full border-collapse text-left text-xs">
                {children}
              </table>
            </div>
          ),
          thead: ({ children }) => (
            <thead className="border-b border-slate-200 bg-slate-50 text-slate-700">
              {children}
            </thead>
          ),
          th: ({ children }) => (
            <th className="whitespace-nowrap px-3 py-2 font-semibold">
              {children}
            </th>
          ),
          td: ({ children }) => (
            <td className="border-t border-slate-100 px-3 py-2 align-top text-slate-700 first:whitespace-nowrap">
              {children}
            </td>
          ),
          hr: () => <hr className="border-slate-200" />,
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
};
